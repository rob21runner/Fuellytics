from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from benchmarks.baseline import fixture
from db import get_db
from fetch_data import fetch_and_store
from main import app
from models import Station, StationFuelCurrent, StationReport
from routes import admin, reports
from tests.test_data_path import database

ORIGIN = {"Origin": "http://testserver"}
ADMIN = ("test-reviewer", "local-test-password")


def report_client(database, monkeypatch):
    fetch_and_store(source=fixture(2), bind=database)

    def session():
        with Session(database) as db:
            yield db
    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    monkeypatch.setenv("PUBLIC_BASE_URL", ORIGIN["Origin"])
    monkeypatch.setattr(admin, "admin_users", [ADMIN[0]])
    monkeypatch.setattr(admin, "admin_passwords", [ADMIN[1]])
    monkeypatch.setattr(admin, "attempts_by_ip", admin.defaultdict(list))
    monkeypatch.setattr(admin, "recent_success_by_ip", {})
    monkeypatch.setattr(reports, "_buckets", reports.OrderedDict())

    def no_message(*args, **kwargs):
        raise AssertionError("Moderation must not send an external message.")
    monkeypatch.setattr(admin.logger, "log_admin_attempt", no_message)
    return TestClient(app)


def sample(**changes):
    return {"id": str(uuid4()), "kind": "price", "fuel": "SP95", "price_mills": 1789,
            "details": "Prix constaté à la pompe", **changes}


def test_submission_retry_and_moderation_preserve_source_data(database, monkeypatch):
    client = report_client(database, monkeypatch)
    body = sample(details="<b>Prix à vérifier</b>")
    initial = client.get("/stations/1").json()
    sent = client.post("/stations/1/reports", json=body, headers=ORIGIN)
    assert sent.status_code == 201 and sent.json() == {"received": True}
    repeat = client.post("/stations/1/reports", json=body, headers=ORIGIN)
    assert repeat.status_code == 200 and repeat.json() == sent.json()
    assert client.post("/stations/2/reports", json=body, headers=ORIGIN).status_code == 409
    assert client.get("/admin/reports").status_code == 401
    assert client.get("/api/admin/reports").status_code == 401
    pending = client.get("/api/admin/reports", auth=ADMIN)
    assert pending.headers["cache-control"] == "private, no-store"
    [item] = pending.json()["reports"]
    assert item["station_id"] == 1 and item["price_mills"] == 1789 and item["official_fuel"]["price"] == 1.799
    assert item["details"] == body["details"] and item["state"] == "pending"
    path = "/api/admin/reports/" + item["id"] + "/decision"
    assert client.post(path, headers=ORIGIN, json={"state": "verified"}).status_code == 401
    assert client.post(path, auth=ADMIN, json={"state": "verified"}).status_code == 403
    assert client.post(path, headers=ORIGIN, auth=ADMIN, json={"state": "verified"}).json() == {"state": "verified"}
    assert client.post(path, headers=ORIGIN, auth=ADMIN, json={"state": "verified"}).status_code == 200
    assert client.post(path, headers=ORIGIN, auth=ADMIN, json={"state": "dismissed"}).status_code == 409
    assert client.get("/api/admin/reports", auth=ADMIN).json()["reports"] == []
    [reviewed] = client.get("/api/admin/reports?state=verified", auth=ADMIN).json()["reports"]
    assert reviewed["reviewed_by"] == ADMIN[0] and reviewed["reviewed_at"]
    with Session(database) as db:
        station = db.get(Station, 1)
        assert db.get(StationFuelCurrent, (1, "SP95")).price == 1.799
        assert (station.brand_name, station.latitude, station.longitude) == (
            initial["brand"], initial["location"]["lat"], initial["location"]["lon"])
        assert db.scalar(select(func.count()).select_from(StationReport)) == 1


def test_anonymous_report_validation_size_and_rate_limit(database, monkeypatch):
    client = report_client(database, monkeypatch)
    path = "/stations/1/reports"
    assert client.post(path, json=sample()).status_code == 403
    assert client.post(path, json=sample(), headers={"Origin": "https://outside.example"}).status_code == 403
    assert client.post(path, content=b"{}", headers=ORIGIN).status_code == 415
    assert client.post(path, content=b"x" * 4097,
                       headers={**ORIGIN, "Content-Type": "application/json"}).status_code == 413
    for changes in ({"fuel": "diesel"}, {"price_mills": 1.789}, {"price_mills": False}, {"price_mills": 0},
                    {"details": "x" * 281}, {"details": "\x00"}, {"latitude": 48.8},
                    {"kind": "brand", "fuel": None, "price_mills": None, "details": " "},
                    {"kind": "rupture", "price_mills": 1800}):
        assert client.post(path, headers=ORIGIN, json=sample(**changes)).status_code == 422
    for changes in (
        {"kind": "brand", "fuel": None, "price_mills": None, "details": "Nouvelle enseigne"},
        {"kind": "location", "fuel": None, "price_mills": None, "details": "Entrée par la rue voisine"},
        {"kind": "rupture", "price_mills": None, "details": ""},
        {}, {}
    ):
        reply = client.post(path, headers=ORIGIN, json=sample(**changes))
        assert reply.status_code == 201, reply.text
    limited = client.post(path, headers=ORIGIN, json=sample())
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
    assert limited.headers["cache-control"] == "private, no-store"
    reports._buckets.clear()
    assert client.post("/stations/9999999999/reports", headers=ORIGIN, json=sample()).status_code == 404


def test_moderation_rejects_empty_or_unpaired_admin_credentials(database, monkeypatch):
    client = report_client(database, monkeypatch)
    monkeypatch.setattr(admin, "admin_users", ["", "other"])
    monkeypatch.setattr(admin, "admin_passwords", [""])
    for credentials in (("", ""), ("other", "guess")):
        assert client.get("/api/admin/reports", auth=credentials,
                          headers={"Referer": "http://testserver/admin"}).status_code == 401
    assert len(admin.attempts_by_ip["testclient"]) == 2


def location_sample(lat, lon, **changes):
    return sample(kind="location", fuel=None, price_mills=None, details="",
                  proposed_latitude=lat, proposed_longitude=lon, **changes)


def test_location_moderation_is_explicit_and_survives_sync(database, monkeypatch):
    client = report_client(database, monkeypatch)
    before = client.get("/stations/1").json()["location"]
    lat, lon = before["lat"] + .001, before["lon"] + .001
    body = location_sample(lat, lon)
    assert client.post("/stations/1/reports", headers=ORIGIN, json=body).status_code == 201
    assert client.get("/stations/1").json()["location"] == before
    reply = client.get("/api/admin/reports?kind=location", auth=ADMIN).json()
    assert reply["counts"]["pending"] == 1
    [item] = reply["reports"]
    assert item["proposed_location"] == {"lat": lat, "lon": lon}
    assert item["original_location"]["lat"] == before["lat"]
    path = "/api/admin/reports/" + item["id"] + "/decision"
    decision = {"state": "verified", "apply_location": True}
    assert client.post(path, headers=ORIGIN, json=decision).status_code == 401
    assert client.post(path, headers=ORIGIN, auth=ADMIN, json={"state": "verified"}).status_code == 422
    assert client.post(path, auth=ADMIN, json=decision).status_code == 403
    assert client.post(path, headers=ORIGIN, auth=ADMIN, json=decision).status_code == 200
    assert client.post(path, headers=ORIGIN, auth=ADMIN, json=decision).status_code == 200
    assert client.post("/stations/1/reports", headers=ORIGIN, json=body).status_code == 200
    after = client.get("/stations/1").json()["location"]
    assert (after["lat"], after["lon"]) == (lat, lon)
    assert after["source"].startswith("manual:community:")
    assert (after["official_lat"], after["official_lon"]) == (before["official_lat"], before["official_lon"])
    reviewed = client.get("/api/admin/reports?state=verified", auth=ADMIN).json()["reports"][0]
    assert reviewed["location_applied_at"] and reviewed["reviewed_by"] == ADMIN[0]
    fetch_and_store(source=fixture(2), bind=database)
    assert client.get("/stations/1").json()["location"] == after


def test_location_out_of_range_partial_invalid_and_stale(database, monkeypatch):
    client = report_client(database, monkeypatch)
    path = "/stations/1/reports"
    before = client.get("/stations/1").json()["location"]
    lat, lon = before["lat"], before["lon"]
    for a,b in [(None, lon), (True,lon), (90.1,lon), (lat+1,lon), (lat,lon)]:
        assert client.post(path, headers=ORIGIN, json=location_sample(a,b)).status_code == 422
    reports._buckets.clear()
    body = location_sample(lat+.001,lon)
    assert client.post(path, headers=ORIGIN, json=body).status_code == 201
    with Session(database) as db:
        station = db.get(Station, 1)
        station.latitude = lat + .002
        station.location_source = "osm"
        db.commit()
    decision = "/api/admin/reports/" + body["id"] + "/decision"
    assert client.post(decision, headers=ORIGIN, auth=ADMIN,
                       json={"state":"verified","apply_location":True}).status_code == 409
    assert client.post(decision, headers=ORIGIN, auth=ADMIN,
                       json={"state":"dismissed"}).status_code == 200
    assert client.get("/stations/1").json()["location"]["lat"] == lat + .002
