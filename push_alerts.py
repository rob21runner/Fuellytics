"""Web Push configuration and bounded dispatch of fresh price observations."""
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import requests
from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.orm import Session

from fuel_data import DISPLAY_NAMES
from models import PushDevice, PushThreshold, Station, StationFuelCurrent

DISPATCH_LOCK = 384759217
LEASE = timedelta(days=365)
MAX_DELIVERIES = 24


@dataclass(frozen=True)
class PushConfig:
    key: object
    public_key: str
    subject: str


@lru_cache(maxsize=4)
def read_key(path, _modified, subject):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePrivateKey, SECP256R1
    from py_vapid import Vapid

    private = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
    if not isinstance(private, EllipticCurvePrivateKey) or not isinstance(private.curve, SECP256R1):
        raise ValueError("VAPID requires a P-256 private key")
    # configuration() validates the contact URI. py-vapid's stricter regex
    # rejects valid HTTPS contact pages with a path, such as /about.
    key = Vapid(private_key=private, conf={"no-strict": True})
    public = key.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    if len(public) != 65:
        raise ValueError("Invalid VAPID key")
    return PushConfig(key, urlsafe_b64encode(public).decode().rstrip("="), subject)


def configuration():
    if os.getenv("WEB_PUSH_ENABLED", "").lower() != "true":
        return None
    path = os.getenv("WEB_PUSH_KEY_FILE", "")
    subject = os.getenv("WEB_PUSH_SUBJECT", "").strip()
    if not path or len(subject) > 250 or any(char.isspace() for char in subject):
        return None
    try:
        parsed = urlsplit(subject)
        https_contact = parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
        email_contact = bool(re.fullmatch(r"mailto:[^@/?#]+@[^@/?#]+\.[^@/?#]+", subject))
        if not (https_contact or email_contact):
            return None
        key_path = Path(path)
        return read_key(str(key_path.resolve()), key_path.stat().st_mtime_ns, subject)
    except (OSError, ValueError, TypeError, ImportError):
        return None


def allowed_endpoint(endpoint):
    if not isinstance(endpoint, str) or not 1 <= len(endpoint) <= 2048:
        return False
    if any(ord(char) <= 32 or ord(char) > 126 for char in endpoint) or "\\" in endpoint:
        return False
    try:
        parsed = urlsplit(endpoint)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.netloc != host or parsed.fragment or
                not parsed.path.startswith("/") or parsed.path == "/"):
            return False
        if host == "fcm.googleapis.com":
            return parsed.path.startswith("/fcm/send/")
        if host == "updates.push.services.mozilla.com":
            return parsed.path.startswith(("/wpush/v1/", "/wpush/v2/"))
        return host.endswith(".push.apple.com") and host.count(".") >= 3
    except ValueError:
        return False


class PushSession(requests.Session):
    """Keep redirects from moving a validated delivery onto a different host."""

    def request(self, method, url, **kwargs):
        if not allowed_endpoint(url):
            raise ValueError("Invalid push service")
        kwargs["allow_redirects"] = False
        return super().request(method, url, **kwargs)


def deliver(device, payload, config, session):
    from py_vapid import VapidException
    from pywebpush import WebPushException, webpush

    try:
        response = webpush(
            {"endpoint": device.endpoint, "keys": {"auth": device.auth, "p256dh": device.p256dh}},
            data=json.dumps(payload, ensure_ascii=False), vapid_private_key=config.key,
            vapid_claims={"sub": config.subject}, timeout=4, ttl=1800, requests_session=session,
            headers={"Urgency": "normal"},
        )
        return "sent" if 200 <= response.status_code < 300 else "retry"
    except WebPushException as error:
        return "expired" if error.response is not None and error.response.status_code in (404, 410) else "retry"
    except (ValueError, VapidException, requests.RequestException):
        return "retry"


def remove_device(db, token_hash):
    db.execute(delete(PushThreshold).where(PushThreshold.device_hash == token_hash))
    db.execute(delete(PushDevice).where(PushDevice.token_hash == token_hash))


def fresh_current(now):
    current = StationFuelCurrent
    return (
        current.is_sold.is_(True), current.is_available.is_(True), current.rupture_type.is_(None),
        current.price > 0, current.price < 10,
        current.source_seen_at >= now - timedelta(seconds=int(os.getenv("SYNC_STALE_SECONDS", "3600"))),
        current.price_updated_at >= now - timedelta(seconds=int(os.getenv("PRICE_STALE_SECONDS", "604800"))),
    )


def payload_for(rows):
    first, price, brand, city = rows[0]
    if len(rows) == 1:
        place = (brand or city or "Votre station")[:80]
        price_label = f"{price:.3f}".replace(".", ",")
        body = f"{place} · {DISPLAY_NAMES[first.fuel_type]} à {price_label} €/L."
    else:
        body = f"{len(rows)} alertes de prix ont atteint leur seuil."
    return {"title": "Fuellytics", "body": body, "url": "/#favoris"}


def dispatch(engine, config=None, send=deliver, now=None):
    config = config or configuration()
    if config is None:
        return {"status": "disabled"}
    now = now or datetime.now(timezone.utc)
    with engine.connect() as connection:
        if connection.dialect.name == "postgresql":
            locked = connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": DISPATCH_LOCK})
            connection.commit()
            if not locked:
                return {"status": "busy"}
        try:
            with Session(bind=connection) as db, PushSession() as session:
                session.trust_env = False
                return process_batch(db, config, send, session, now)
        finally:
            if connection.dialect.name == "postgresql":
                connection.rollback()
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": DISPATCH_LOCK})
                connection.commit()


def process_batch(db, config, send, session, now):
    threshold, current, device = PushThreshold, StationFuelCurrent, PushDevice
    expired = select(device.token_hash).where(device.updated_at < now - LEASE)
    if db.bind.dialect.name == "sqlite":
        db.execute(delete(threshold).where(threshold.device_hash.in_(expired)))
    db.execute(delete(device).where(device.updated_at < now - LEASE))
    fuel_join = and_(current.station_id == threshold.station_id, current.fuel_type == threshold.fuel_type)
    eligible = fresh_current(now)
    price_mills = func.round(current.price * 1000)
    # Only a confirmed price at or above the threshold rearms a notification.
    reset = select(current.station_id).where(fuel_join, *eligible, price_mills >= threshold.threshold).exists()
    db.execute(update(threshold).where(threshold.latched.is_(True), reset).values(latched=False))
    due = (threshold.latched.is_(False), price_mills < threshold.threshold, *eligible)
    has_alert = select(threshold.station_id).join(current, fuel_join).where(
        threshold.device_hash == device.token_hash, *due).exists()
    devices = db.scalars(select(device.token_hash).where(
        has_alert, or_(device.last_attempt_at.is_(None), device.last_attempt_at <= now - timedelta(minutes=10))
    ).order_by(device.last_attempt_at.asc().nulls_first(), device.token_hash).limit(MAX_DELIVERIES)).all()
    db.commit()
    counts = {"status": "ok", "sent": 0, "expired": 0, "retry": 0}
    for token_hash in devices:
        # Serialize alert edits and one short send for this subscription only.
        subscriber = db.scalar(select(device).where(device.token_hash == token_hash).with_for_update())
        if subscriber is None:
            db.rollback()
            continue
        rows = db.execute(select(threshold, current.price, Station.brand_name, Station.ville).join(
            current, fuel_join).join(Station, Station.id == threshold.station_id).where(
                threshold.device_hash == token_hash, *due
        ).order_by(threshold.station_id, threshold.fuel_type)).all()
        if not rows:
            db.rollback()
            continue
        result = send(subscriber, payload_for(rows), config, session)
        counts[result] += 1
        if result == "expired":
            remove_device(db, token_hash)
        else:
            subscriber.last_attempt_at = now
            if result == "sent":
                for rule, *_ in rows:
                    rule.latched = True
        db.commit()
    return counts
