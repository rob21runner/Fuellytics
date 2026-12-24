"""Opt-in Web Push subscriptions. Anonymous device credentials are capability tokens."""
from base64 import urlsafe_b64decode
from collections import OrderedDict, deque
from datetime import datetime, timezone
import hashlib
import json
import re
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from billing import insert_for
from db import get_db
from fuel_data import FUELS
from models import PushDevice, PushThreshold, Station
from push_alerts import allowed_endpoint, configuration, remove_device
from routes.account import same_origin

router = APIRouter(prefix="/price-notifications", tags=["price notifications"])
MAX_BODY = 28672
_buckets = OrderedDict()
_lock = Lock()


def decode_key(value, length):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid key")
    raw = urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if len(raw) != length:
        raise ValueError("Invalid key length")
    return raw


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stationId: StrictInt = Field(gt=0, le=9007199254740991)
    fuel: str = Field(max_length=8)
    threshold: StrictInt = Field(ge=1, le=9999)

    @model_validator(mode="after")
    def supported_fuel(self):
        if self.fuel not in FUELS:
            raise ValueError("Unknown fuel")
        return self


class DeviceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(max_length=2048)
    p256dh: str = Field(max_length=88)
    auth: str = Field(max_length=24)
    rules: list[Rule] = Field(max_length=300)

    @model_validator(mode="after")
    def valid_subscription(self):
        from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey, SECP256R1

        if not allowed_endpoint(self.endpoint):
            raise ValueError("Unsupported push service")
        EllipticCurvePublicKey.from_encoded_point(SECP256R1(), decode_key(self.p256dh, 65))
        decode_key(self.auth, 16)
        if len({(rule.stationId, rule.fuel) for rule in self.rules}) != len(self.rules):
            raise ValueError("Duplicate thresholds")
        return self


def device_token(request: Request, authorization: str = Header(default="")):
    same_origin(request)
    if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", authorization):
        raise HTTPException(401, "Ce navigateur n’est pas inscrit.")
    return hashlib.sha256(authorization[7:].encode()).hexdigest()


def limit(request):
    key = request.client.host if request.client else "unknown"
    now = monotonic()
    with _lock:
        bucket = _buckets.setdefault(key, deque())
        while bucket and now - bucket[0] >= 600:
            bucket.popleft()
        if len(bucket) >= 60:
            raise HTTPException(429, "Trop de modifications. Réessayez dans quelques minutes.")
        bucket.append(now)
        _buckets.move_to_end(key)
        while len(_buckets) > 1024:
            _buckets.popitem(last=False)


async def settings_body(request: Request, _token: str = Depends(device_token)):
    limit(request)
    if configuration() is None:
        raise HTTPException(503, "Notifications momentanément indisponibles.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Format de demande invalide.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Demande trop volumineuse.")
        body.extend(chunk)
    try:
        return DeviceSettings.model_validate(json.loads(body))
    except (ValueError, RecursionError):
        raise HTTPException(422, "Abonnement ou seuils incompatibles.") from None


@router.get("/config")
def config():
    settings = configuration()
    return {"enabled": settings is not None, "public_key": settings.public_key if settings else None}


@router.put("/device")
def save_device(settings: DeviceSettings = Depends(settings_body), token_hash: str = Depends(device_token),
                db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    device = db.scalar(select(PushDevice).where(PushDevice.token_hash == token_hash).with_for_update())
    if device is None:
        statement = insert_for(db, PushDevice).values(
            token_hash=token_hash, endpoint=settings.endpoint, p256dh=settings.p256dh,
            auth=settings.auth, updated_at=now
        ).on_conflict_do_nothing()
        db.execute(statement)
        device = db.scalar(select(PushDevice).where(PushDevice.token_hash == token_hash).with_for_update())
    if device is None or device.endpoint != settings.endpoint:
        # A browser must detach the old subscription before registering a replacement.
        raise HTTPException(409, "Renouvelez l’abonnement aux notifications sur cet appareil.")
    device.p256dh, device.auth, device.updated_at = settings.p256dh, settings.auth, now
    requested = {(rule.stationId, rule.fuel): rule.threshold for rule in settings.rules}
    ids = {station for station, _ in requested}
    valid_ids = set(db.scalars(select(Station.id).where(Station.id.in_(ids)))) if ids else set()
    requested = {key: value for key, value in requested.items() if key[0] in valid_ids}
    current = db.scalars(select(PushThreshold).where(PushThreshold.device_hash == token_hash)).all()
    for rule in current:
        key = (rule.station_id, rule.fuel_type)
        value = requested.pop(key, None)
        if value is None:
            db.delete(rule)
        elif value != rule.threshold:
            rule.threshold = value
            rule.latched = False
    for (station, fuel), value in requested.items():
        db.add(PushThreshold(device_hash=token_hash, station_id=station, fuel_type=fuel,
                             threshold=value, latched=False))
    db.commit()
    return {"enabled": True}


@router.delete("/device", status_code=204)
def stop_device(request: Request, token_hash: str = Depends(device_token), db: Session = Depends(get_db)):
    limit(request)
    if db.scalar(select(PushDevice.token_hash).where(PushDevice.token_hash == token_hash).with_for_update()):
        remove_device(db, token_hash)
        db.commit()
    return Response(status_code=204)
