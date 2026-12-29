from datetime import datetime
from fastapi.testclient import TestClient
from main import app
from routes import admin
from sqlalchemy import select
from sqlalchemy.orm import Session
from audience_models import PageDelivery
from models import Interaction
from product_metrics import PARIS
from routes.audience import DAY_COOKIE
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, ORIGIN, report_client


def test_default_browser_estimate_no_identifiers_and_separate_refusal(database, monkeypatch):
    monkeypatch.setenv("PAGE_DELIVERY_COUNTS", "true")
    client = report_client(database, monkeypatch)
    monkeypatch.setattr(admin.logger, 'log_admin_attempt', lambda *args: None)
    day = datetime.now(PARIS).date().isoformat()
    endpoint = "/privacy/daily-audience"
    path = f"/api/admin/page-deliveries?from={day}&to={day}"
    assert client.post(endpoint, headers={"Origin": "https://evil.test"}).status_code == 403
    response = client.post(endpoint, headers=ORIGIN)
    assert response.status_code == 204
    assert client.cookies.get(DAY_COOKIE) == day
    assert "httponly" in response.headers["set-cookie"].lower()
    assert response.headers["cache-control"] == "private, no-store"
    assert client.post(endpoint, headers=ORIGIN).status_code == 204
    result = client.get(path, auth=ADMIN).json()
    assert result["total"] == 0
    assert result["daily_browsers"]["total"] == 1

    # A separate browser gets the same date marker, not a unique identifier.
    other = TestClient(app)
    assert other.post(endpoint, headers=ORIGIN).status_code == 204
    assert other.cookies.get(DAY_COOKIE) == day
    assert client.get(path, auth=ADMIN).json()["daily_browsers"]["total"] == 2

    # An existing denial (old app sends only analytics=false) remains a denial.
    other.cookies.clear()
    assert other.post("/privacy/preferences", headers=ORIGIN, json={"analytics": False}).status_code == 200
    assert other.post(endpoint, headers=ORIGIN).status_code == 204
    assert other.cookies.get(DAY_COOKIE) is None
    # Explicit basic-only preference is separate from detailed opt-in.
    assert other.post("/privacy/preferences", headers=ORIGIN, json={"analytics":False,"basic":True}).status_code == 200
    assert other.post(endpoint, headers=ORIGIN).status_code == 204
    assert other.cookies.get(DAY_COOKIE) == day
    assert other.post("/track/", json={}).status_code == 204
    other.cookies.clear()
    for signal in ({"DNT":"1"}, {"Sec-GPC":"1"}):
        assert other.post(endpoint, headers={**ORIGIN, **signal}).status_code == 204
        assert other.cookies.get(DAY_COOKIE) is None
    assert other.post("/privacy/preferences", headers=ORIGIN, json={"analytics":False,"basic":False}).status_code == 200
    assert other.post(endpoint,headers=ORIGIN).status_code == 204
    assert other.cookies.get(DAY_COOKIE) is None
    with Session(database) as db:
        rows=db.scalars(select(PageDelivery)).all()
        assert [(r.day.isoformat(),r.page,r.count) for r in rows] == [(day,"daily_browser",3)]
        assert db.scalars(select(Interaction)).all() == []
    assert client.get(path).status_code == 401
    monkeypatch.setenv("DAILY_BROWSER_COUNTS", "false")
    other.cookies.clear()
    assert other.post(endpoint, headers=ORIGIN).status_code == 204
    assert other.cookies.get(DAY_COOKIE) is None
    assert other.get(path,auth=ADMIN).json()["daily_browsers"]["enabled"] is False
    monkeypatch.setenv("PAGE_DELIVERY_COUNTS", "false")
    other.cookies.clear()
    assert other.post(endpoint, headers=ORIGIN).status_code == 204
    assert other.cookies.get(DAY_COOKIE) is None
