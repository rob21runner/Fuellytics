from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from models import EnrichmentRun, Station, StationReport, SyncRun
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, report_client


def test_overview_requires_admin_and_only_returns_aggregates(database, monkeypatch):
    client = report_client(database, monkeypatch)
    now = datetime.now(timezone.utc)
    with Session(database) as db:
        station = db.get(Station, 1)
        station.brand_name = "Example"
        station.location_source = "manual"
        db.add(StationReport(id=str(uuid4()), station_id=1, kind="location",
                             details="Sensitive details must never appear in overview", state="pending", created_at=now))
        db.add(EnrichmentRun(started_at=now-timedelta(seconds=30), finished_at=now,
                             status="success", source_sha256="test-only", applied_count=1,
                             error_summary="Never return raw errors"))
        db.add(SyncRun(started_at=now+timedelta(seconds=1), finished_at=now+timedelta(seconds=2),
                       status="failed", price_count=3, error_count=2, error_summary="Do not expose database exceptions"))
        db.commit()

    endpoint = "/api/admin/overview"
    assert client.get(endpoint).status_code == 401
    result = client.get(endpoint, auth=ADMIN, headers={"Referer": "http://testserver/admin"})
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "private, no-store"
    data = result.json()
    assert data["stations"]["total"] == 2
    assert data["stations"]["branded"] == 1
    assert data["stations"]["corrected_locations"] == 1
    assert data["reports"]["pending"] == 1
    assert data["reports"]["pending_by_kind"] == {"location": 1}
    assert data["sync"]["status"] == "failed"
    assert data["sync"]["last_success_at"]
    assert data["sync"]["duration_ms"] == 1000
    assert data["sync"]["error_count"] == 2
    assert data["enrichment"]["applied_count"] == 1
    assert "Sensitive details" not in result.text
    assert "raw errors" not in result.text
    assert "database exceptions" not in result.text


def test_overview_handles_no_reports_and_no_successful_sync(database, monkeypatch):
    client = report_client(database, monkeypatch)
    with Session(database) as db:
        db.query(SyncRun).delete()
        db.commit()
    data = client.get("/api/admin/overview", auth=ADMIN, headers={"Referer": "http://testserver/admin"}).json()
    assert data["reports"]["pending"] == 0
    assert data["reports"]["pending_by_kind"] == {}
    assert data["sync"]["stale"] is True
    assert data["sync"]["last_success_at"] is None
    assert data["enrichment"]["status"] is None
