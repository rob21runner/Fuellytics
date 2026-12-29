from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Interaction, Purchase
from product_metrics import period_bounds
from routes import cities
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, ORIGIN, report_client


def event_payload(kind, user, **data):
    return {"type": kind, "userId": user, "page": "/", "data": data}


def test_new_product_events_respect_consent_and_store_only_allowed_fields(database, monkeypatch):
    client = report_client(database, monkeypatch)
    monkeypatch.setattr(cities, "catalog", cities.CityCatalog())
    user, view = str(uuid4()), str(uuid4())
    event = event_payload("stationOpen", user, viewId=view, fuel="SP95", stationId=999,
                          latitude=44.6, longitude=2.1, query="private text")
    assert client.post("/track/", json=event).status_code == 204
    with Session(database) as db:
        assert db.scalars(select(Interaction)).all() == []
    assert client.post("/privacy/preferences", headers=ORIGIN, json={"analytics": True}).status_code == 200
    assert client.post("/track/", json=event).status_code == 200
    valid_events = [
        ("navigationLaunch", {"viewId": view, "url": "https://example.test/?coordinates=111"}, {"viewId": view}),
        ("comparisonStart", {"liters": 30, "origin": {"lat": 48}}, {}),
        ("comparisonResult", {"result": "road", "departure": [48, 2]}, {"result": "road"}),
        ("citySearch", {"city": "paris", "query": "75001"}, {"city": "paris"}),
        ("adImpression", {"placement": "station", "sponsor": "Example"}, {"placement": "station"}),
        ("adClick", {"placement": "station", "sponsor": "Example", "url": "https://example.test"}, {"placement": "station"}),
        ("checkoutStart", {"mode": "test", "email": "test@example.test"}, {"mode": "test"}),
    ]
    for kind, raw, _ in valid_events:
        assert client.post("/track/", json=event_payload(kind, user, **raw)).status_code == 200
    for kind, data in [
        ("navigationLaunch", {"viewId": "invalid"}),
        ("comparisonResult", {"result": "GPS:48.2,2.1"}),
        ("citySearch", {"city": "personal-address-unknown"}),
        ("adImpression", {"placement": "third-party"}),
        ("adClick", {"placement": "third-party"}),
        ("checkoutStart", {"mode": "unvalidated"}),
    ]:
        assert client.post("/track/", json=event_payload(kind, user, **data)).status_code == 422
    assert client.post("/privacy/preferences", headers=ORIGIN, json={"analytics": False}).status_code == 200
    assert client.post("/track/", json=event).status_code == 204
    with Session(database) as db:
        actual = {row.type: row.data for row in db.scalars(select(Interaction))}
    assert actual == {"stationOpen": {"viewId": view, "fuel": "SP95"},
                      **{kind: expected for kind, _, expected in valid_events}}


def test_admin_product_is_aggregated_and_navigation_matches_open_by_visitor_and_period(database, monkeypatch):
    client = report_client(database, monkeypatch)
    monkeypatch.setattr(cities, "catalog", cities.CityCatalog())
    start, end = period_bounds(date(2026, 10, 25), date(2026, 10, 25))  # Winter-time transition.
    assert end - start == timedelta(hours=25)
    t = start.replace(tzinfo=None)
    a, b = str(uuid4()), str(uuid4())
    view, other_view = str(uuid4()), str(uuid4())
    rows = [
        ("stationOpen", a, {"viewId": view, "fuel": "SP95"}, t),
        ("stationOpen", a, {"viewId": view, "fuel": "SP95"}, t),
        ("stationOpen", b, {"viewId": other_view, "fuel": "SP95"}, t + timedelta(hours=24)),
        ("navigationLaunch", a, {"viewId": view}, t),
        ("navigationLaunch", a, {"viewId": view}, t),
        ("navigationLaunch", a, {"viewId": other_view}, t),  # Wrong visitor.
        ("navigationLaunch", b, {"viewId": other_view}, end.replace(tzinfo=None)),  # Outside the period.
        ("comparisonStart", a, {}, t),
        ("comparisonResult", a, {"result": "road"}, t),
        ("citySearch", b, {"city": "paris"}, t),
        ("fuelChange", a, {"fuel": "SP95"}, t),
        ("adImpression", a, {"placement": "station"}, t),
        ("adClick", a, {"placement": "station"}, t),
        ("checkoutStart", a, {"mode": "test"}, t),
    ]
    with Session(database) as db:
        db.add_all(Interaction(type=kind, user_id=user, page="/", data=data, timestamp=when)
                   for kind, user, data, when in rows)
        db.add(Purchase(id=str(uuid4()), request_key=str(uuid4()), browser_hash="hash",
                        created_at=start, paid_at=start, status="paid", livemode=False))
        db.commit()
    path = "/api/admin/product?from=2026-10-25&to=2026-10-25"
    assert client.get(path).status_code == 401
    response = client.get(path, auth=ADMIN)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert view not in response.text and a not in response.text and "user_id" not in response.text
    assert response.json() == {
        "station_views": 2, "navigation_views": 1,
        "comparison_starts": 1, "comparison_results": {"road": 1},
        "fuel_selections": [{"fuel": "SP95", "count": 1}],
        "city_searches": [{"name": "Paris", "department": "Paris", "count": 1}],
        "ad_impressions": {"splash": 0, "station": 1}, "ad_clicks": {"splash": 0, "station": 1}, "checkout_starts": {"live": 0, "test": 1},
        "paid_purchases": {"live": 0, "test": 1},
    }
    assert client.get("/api/admin/product?from=2024-01-01&to=2026-01-01", auth=ADMIN).status_code == 422
    assert client.get("/api/admin/product?from=2026-01-02&to=2026-01-01", auth=ADMIN).status_code == 422
