"""Advertising admin writes, public suppression and consented metrics."""
import base64
import struct
import zlib
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from advertising_models import AdCampaign
from monetization import DEVICE_COOKIE, consent_value, CONSENT_COOKIE
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, ORIGIN, report_client
from tests.test_monetization import paid_user
import billing
from routes import admin

PATH = "/api/admin/advertising"


@pytest.fixture
def client(database, monkeypatch):
    client = report_client(database, monkeypatch)
    monkeypatch.setattr(admin.logger, "log_admin_attempt", lambda *args: None)
    monkeypatch.setenv("ADS_ENABLED", "true")
    monkeypatch.setenv("AD_TITLE", "Sponsor historique")
    monkeypatch.setenv("AD_TEXT", "Campagne de test")
    monkeypatch.setenv("AD_URL", "https://sponsor.example/")
    monkeypatch.delenv("AD_IMAGE", raising=False)
    monkeypatch.setenv("PAYMENTS_MODE", "test")
    return client


def body(**changes):
    return dict(enabled=True, title="Partenaire", text="Offre <script> textuelle",
                url="https://partner.example/offre", image_action="remove", **changes) if not changes else {
                    **body(), **changes
                }


def png(width=1, height=1):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00\x12\x34\x56\xff" * width) * height))
            + chunk(b"IEND", b""))


def send(client, **changes):
    return client.put(PATH, json=body(**changes), auth=ADMIN, headers=ORIGIN)


def test_advertising_access_override_environment_and_reset(client, database):
    assert client.get("/admin/advertising").status_code == 401
    assert client.get(PATH).status_code == 401
    assert client.put(PATH, json=body(), headers=ORIGIN).status_code == 401
    assert client.put(PATH, json=body(), auth=ADMIN, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/admin/advertising", auth=ADMIN).status_code == 200
    assert client.get(PATH, auth=ADMIN).json()["campaign"]["source"] == "environment"
    assert client.get("/ads/banner").json()["title"] == "Sponsor historique"
    assert send(client).status_code == 200
    assert client.get("/ads/banner").json() == {
        "title": "Partenaire", "text": "Offre <script> textuelle", "url": "https://partner.example/offre", "image": None
    }
    # HTML bootstrap escapes arbitrary textual sponsor strings.
    html = client.get("/").text
    assert "Partenaire" in html and "Offre <script> textuelle" not in html
    assert send(client, enabled=False).status_code == 200
    assert client.get("/ads/banner").status_code == 204
    assert client.get("/monetization/status").json()["campaign"] is None
    assert client.delete(PATH, auth=ADMIN, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.delete(PATH, auth=ADMIN, headers=ORIGIN).status_code == 200
    assert client.get("/ads/banner").json()["title"] == "Sponsor historique"


@pytest.mark.parametrize("changes", [
    {"url": "http://example.test/"},
    {"url": "https://trusted.example@evil.example/"},
    {"url": "https://example.test/\\foo"},
    {"url": "https://example.test/\nabc"},
    {"title": ""},
    {"text": "bad\x00text"},
    {"image_action": "local", "image_path": "/static/ads/../../secret.png"},
    {"image_action": "local", "image_path": "https://remote.example/t.png"},
    {"image_action": "local", "image_path": "/static/ads/missing-test.png"},
    {"image_action": "upload", "image_base64": base64.b64encode(b"<svg></svg>").decode()},
    {"image_action": "upload", "image_base64": base64.b64encode(png(701, 1)).decode()},
])
def test_bad_campaign_is_rejected(client, database, changes):
    assert send(client, **changes).status_code == 422
    with Session(database) as db:
        assert db.get(AdCampaign, 1) is None


def test_uploaded_image_and_paid_user_suppression(client, database):
    data = base64.b64encode(png()).decode()
    response = send(client, image_action="upload", image_base64=data)
    assert response.status_code == 200, response.text
    value = response.json()["campaign"]
    assert value["uploaded"] and "image_data" not in response.text and data not in response.text
    admin_image = value["image_preview"]
    assert client.get(admin_image).status_code == 401
    loaded = client.get(admin_image, auth=ADMIN)
    assert loaded.content == png()
    assert loaded.headers["content-type"] == "image/png"
    assert loaded.headers["x-content-type-options"] == "nosniff"
    image_url = client.get("/ads/banner").json()["image"]
    assert client.get(image_url).content == png()
    uid = paid_user(database)
    with Session(database) as db:
        token, _ = billing.activate_device(db, uid, "QA", email_verified=True)
        db.commit()
    client.cookies.set(DEVICE_COOKIE, token)
    assert client.get("/ads/banner").status_code == 204
    assert client.get(image_url).status_code == 404
    assert client.get("/monetization/status").json()["campaign"] is None
    client.cookies.delete(DEVICE_COOKIE)
    assert send(client, enabled=False, image_action="keep").status_code == 200
    assert client.get(image_url).status_code == 404
    assert client.get(admin_image, auth=ADMIN).content == png()
    assert send(client, enabled=False, image_action="remove").status_code == 200
    assert client.get(admin_image, auth=ADMIN).status_code == 404


def test_click_metrics_are_consent_gated_and_no_revenue_is_invented(client):
    uid = str(uuid4())
    data = {"type": "adClick", "userId": uid, "page": "/", "data": {"placement": "station", "sponsor": "not stored"}}
    assert client.post("/track/", json=data).status_code == 204
    assert client.get(PATH, auth=ADMIN).json()["metrics"]["clicks"]["station"] == 0
    client.cookies.set(CONSENT_COOKIE, consent_value(True))
    assert client.post("/track/", json=data).status_code == 200
    data["type"] = "adImpression"
    assert client.post("/track/", json=data).status_code == 200
    result = client.get(PATH, auth=ADMIN).json()
    assert result["metrics"]["clicks"]["station"] == 1
    assert result["metrics"]["impressions"]["station"] == 1
    assert "revenue" not in result["metrics"]


def test_public_map_stays_available_if_advertising_migration_missing(client, database):
    AdCampaign.__table__.drop(database)
    assert client.get("/").status_code == 200
    assert client.get("/ads/banner").status_code == 204
    assert client.get("/monetization/status").json()["campaign"] is None
    assert client.get(PATH, auth=ADMIN).status_code == 503

def test_public_campaign_query_does_not_read_image_blob(client, database):
    from advertising import campaign
    from sqlalchemy import event
    response = send(client, image_action="upload", image_base64=base64.b64encode(png()).decode())
    assert response.status_code == 200
    queries = []
    def capture(conn, cursor, statement, params, context, many):
        queries.append(statement.lower())
    event.listen(database, "before_cursor_execute", capture)
    try:
        with Session(database) as db:
            assert campaign(db)["image"].startswith("/ads/creative/")
    finally:
        event.remove(database, "before_cursor_execute", capture)
    assert any("ad_campaign" in sql for sql in queries)
    assert all("image_data" not in sql for sql in queries)

def test_advertising_history_groups_projected_columns(client, database):
    """Regression: real PG rejects separately bound JSON expressions in GROUP BY."""
    from sqlalchemy.dialects import postgresql
    from routes.advertising import history
    from models import Interaction
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import event
    with Session(database) as db:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        for placement, kind, age in (("splash", "adImpression", 1), ("station", "adImpression", 0),
                                     ("station", "adClick", 0), ("station", "adClick", 0),
                                     ("splash", "adClick", 31)):
            db.add(Interaction(type=kind, user_id=str(uuid4()), page="/", data={"placement": placement},
                               timestamp=now-timedelta(days=age)))
        db.commit()
        compiled=[]
        def record(conn, clause, multi, params, execution_options):
            compiled.append(str(clause.compile(dialect=postgresql.dialect())))
        event.listen(database, "before_execute", record)
        try:
            result = history(db)
        finally:
            event.remove(database, "before_execute", record)
    assert result["impressions"] == {"splash": 1, "station": 1}
    assert result["clicks"] == {"splash": 0, "station": 2}
    assert "GROUP BY anon_1.event_type, anon_1.placement" in compiled[-1]
    assert compiled[-1].count("interactions.data") == 1
