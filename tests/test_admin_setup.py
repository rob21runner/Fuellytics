from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from models import UserAccount, Purchase, Entitlement, Interaction
from routes import admin_setup
from tests.test_data_path import database
from tests.test_monetization import paid_user
from tests.test_station_reports import ADMIN, report_client


def test_setup_admin_readiness_and_support(database, monkeypatch, tmp_path):
    client = report_client(database, monkeypatch)
    client.headers.update({"Referer":"http://testserver/admin"})
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_never_expose")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_never_expose")
    monkeypatch.setenv("APP_SECRET", "secret-not-for-output-" * 3)
    monkeypatch.setenv("PAYMENTS_MODE", "test")
    monkeypatch.setenv("SMTP_HOST", "relay.example")
    monkeypatch.setenv("MAIL_FROM", "support@example.test")
    legacy = tmp_path / "legacy.json"
    legacy.write_text('{"schema":1,"events":66,"visitors":21,"pageviews":30,"station_clicks":4,"first_day":"2026-12-03","last_day":"2026-12-28","private":"must not appear"}')
    monkeypatch.setenv("LEGACY_ANALYTICS_SUMMARY_FILE", str(legacy))
    uid = paid_user(database)
    now = datetime.now(timezone.utc)
    with Session(database) as db:
        db.add(Purchase(id=str(uuid4()), request_key=str(uuid4()), browser_hash="hash-private", user_id=uid,
                        status="paid", livemode=False, single_device=False, created_at=now, paid_at=now))
        db.add(Interaction(user_id=str(uuid4()), type="pageview", page="/", data={}, timestamp=now))
        db.commit()

    endpoint = "/api/admin/setup"
    assert client.get(endpoint).status_code == 401
    result = client.get(endpoint, auth=ADMIN)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "private, no-store"
    d = result.json()
    assert d["checkout_ready"] and d["recovery_ready"]
    assert d["purchases"]["gross_active_cents"] == 200
    assert d["audience"]["events"] == 1
    assert d["audience"]["legacy"]["visitors"] == 21
    assert "must not appear" not in result.text
    assert "never_expose" not in result.text
    assert "hash-private" not in result.text
    assert client.get(endpoint + "/customer/" + uid).status_code == 401
    info = client.get(endpoint + "/customer/" + uid, auth=ADMIN).json()
    assert info["reference"] == uid and info["ad_free"]
    assert info["email_hint"].endswith("@example.com") and uid not in info["email_hint"]
    assert client.get(endpoint + "/customer/" + str(uuid4()), auth=ADMIN).status_code == 404


def test_legacy_export_aggregate_only(tmp_path):
    import sqlite3
    from scripts.export_legacy_audience import summarize
    path = tmp_path / "v1.db"
    with sqlite3.connect(path) as db:
        db.execute("create table interactions(user_id text, type text, timestamp text)")
        db.executemany("insert into interactions values (?,?,?)", [
            ("private-identifier-a","pageview","2026-12-03 23:30:00"),
            ("private-identifier-a","stationClick","2026-12-04 10:00:00"),
            ("private-identifier-b","pageview","2026-12-04 12:00:00"),
        ])
    assert summarize(path) == dict(schema=1,events=3,visitors=2,pageviews=2,station_clicks=1,
                                   first_day="2026-12-04",last_day="2026-12-04")
