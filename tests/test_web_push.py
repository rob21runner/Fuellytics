from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
import requests
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from models import PushDevice, PushThreshold, StationFuelCurrent
from push_alerts import PushSession, allowed_endpoint, configuration, deliver, dispatch
from routes import push
from tests.test_data_path import database
from tests.test_station_reports import ORIGIN, report_client

AUTHORIZATION = {**ORIGIN, "Authorization": "Bearer " + "x" * 43}
TARGET = "/price-notifications/device"


def base64url(value):
    return urlsafe_b64encode(value).decode().rstrip("=")


def setup_config(monkeypatch, tmp_path):
    key_path = tmp_path / "test-vapid.pem"
    key_path.write_bytes(generate_private_key(SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    monkeypatch.setenv("WEB_PUSH_ENABLED", "true")
    monkeypatch.setenv("WEB_PUSH_KEY_FILE", str(key_path))
    monkeypatch.setenv("WEB_PUSH_SUBJECT", "mailto:test@example.test")
    return configuration()


def rules_body():
    key = generate_private_key(SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {
        "endpoint": "https://fcm.googleapis.com/fcm/send/" + uuid4().hex,
        "p256dh": base64url(key), "auth": base64url(b"0" * 16),
        "rules": [{"stationId": 1, "fuel": "SP95", "threshold": 1800}]
    }


def test_subscription_is_opt_in_private_and_can_be_removed(database, monkeypatch, tmp_path):
    client = report_client(database, monkeypatch)
    monkeypatch.setattr(push, "_buckets", push.OrderedDict())
    monkeypatch.setenv("WEB_PUSH_ENABLED", "false")
    assert client.get("/price-notifications/config").json() == {"enabled": False, "public_key": None}
    body = rules_body()
    assert client.put(TARGET, headers=AUTHORIZATION, json=body).status_code == 503
    settings = setup_config(monkeypatch, tmp_path)
    assert settings and len(settings.public_key) == 87
    assert client.get("/price-notifications/config").json() == {"enabled": True, "public_key": settings.public_key}
    assert client.put(TARGET, headers=ORIGIN, json=body).status_code == 401
    assert client.put(TARGET, headers={**AUTHORIZATION, "Origin": "https://other.example"}, json=body).status_code == 403
    for unsupported in ("http://fcm.googleapis.com/fcm/send/test", "https://127.0.0.1/push",
                        "https://fcm.googleapis.com@127.0.0.1/fcm/send/test",
                        "https://fcm.googleapis.com:444/fcm/send/test", "https://fcm.googleapis.com/other/test",
                        "https://fcm.googleapis.com.example.test/fcm/send/test"):
        assert not allowed_endpoint(unsupported)
        assert client.put(TARGET, headers=AUTHORIZATION, json={**body, "endpoint": unsupported}).status_code == 422
    assert allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/example")
    assert allowed_endpoint("https://web.push.apple.com/example")
    saved = client.put(TARGET, headers=AUTHORIZATION, json=body)
    assert saved.status_code == 200 and saved.headers["Cache-Control"] == "private, no-store"
    assert client.put(TARGET, headers={**ORIGIN, "Authorization": "Bearer " + "y" * 43}, json=body).status_code == 409
    with Session(database) as db:
        assert db.scalar(select(PushDevice.token_hash)) != "x" * 43
        assert db.scalar(select(PushThreshold.threshold)) == 1800
    assert client.delete(TARGET, headers=AUTHORIZATION).status_code == 204
    assert client.delete(TARGET, headers=AUTHORIZATION).status_code == 204
    with Session(database) as db:
        assert db.scalars(select(PushDevice)).all() == db.scalars(select(PushThreshold)).all() == []


def test_threshold_dispatch_respects_freshness_and_deduplicates(database, monkeypatch, tmp_path):
    client = report_client(database, monkeypatch)
    config = setup_config(monkeypatch, tmp_path)
    saved = rules_body()
    assert client.put(TARGET, headers=AUTHORIZATION, json=saved).status_code == 200
    clock = datetime.now(timezone.utc)
    send_calls = []
    outcome = "sent"

    def send(device, payload, config, session):
        send_calls.append(payload)
        return outcome

    def observation(minutes, **fields):
        when = clock + timedelta(minutes=minutes)
        values = dict(price=1.799, is_sold=True, is_available=True, rupture_type=None,
                      price_updated_at=when, source_seen_at=when)
        values.update(fields)
        with database.begin() as conn:
            conn.execute(update(StationFuelCurrent).where(
                StationFuelCurrent.station_id == 1, StationFuelCurrent.fuel_type == "SP95").values(**values))
        return dispatch(database, config, send, now=when)

    assert observation(0, price=1.8)["sent"] == 0
    assert observation(30, price_updated_at=clock - timedelta(days=8))["sent"] == 0
    assert observation(60, rupture_type="temporaire")["sent"] == 0
    assert observation(90)["sent"] == 1
    assert "1,799 €/L" in send_calls[-1]["body"] and send_calls[-1]["url"] == "/#favoris"
    assert client.put(TARGET, headers=AUTHORIZATION, json=saved).status_code == 200
    assert observation(120)["sent"] == 0
    assert observation(150, price=1.850, is_available=False)["sent"] == 0
    assert observation(180)["sent"] == 0
    assert observation(210, price=1.8)["sent"] == 0  # Re-arms only after an eligible observation.
    outcome = "retry"
    assert observation(240)["retry"] == 1
    outcome = "expired"
    assert observation(270)["expired"] == 1
    assert len(send_calls) == 3
    with Session(database) as db:
        assert db.scalars(select(PushDevice)).all() == db.scalars(select(PushThreshold)).all() == []


def test_push_transport_signs_and_encrypts_without_following_redirects(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from base64 import urlsafe_b64decode
    import json

    setup_config(monkeypatch, tmp_path)
    subject = "https://fuel.example/about#contact"
    monkeypatch.setenv("WEB_PUSH_SUBJECT", subject)
    config = configuration()
    body = rules_body()
    device = SimpleNamespace(endpoint=body["endpoint"], auth=body["auth"], p256dh=body["p256dh"])
    calls = []

    def intercept(self, method, url, **kwargs):
        assert url == device.endpoint and method == "POST"
        assert kwargs["allow_redirects"] is False
        authorization = kwargs["headers"]["authorization"]
        assert authorization.startswith("vapid t=")
        claims = authorization.split(",", 1)[0].split(".")[1]
        assert json.loads(urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["sub"] == subject
        assert kwargs["headers"]["content-encoding"] == "aes128gcm"
        assert b"secret price body" not in kwargs["data"]
        calls.append(url)
        response = requests.Response()
        response.status_code = 201
        return response

    monkeypatch.setattr(requests.Session, "request", intercept)
    with PushSession() as session:
        assert deliver(device, {"body": "secret price body"}, config, session) == "sent"
    assert len(calls) == 1
