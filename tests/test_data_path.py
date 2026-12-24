import copy
import importlib.util
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, func, event, update, text
from sqlalchemy.orm import Session
from fastapi import FastAPI
from fastapi.testclient import TestClient
from db import Base, get_db
from models import Station, Prix, Rupture, StationFuelCurrent, SyncRun
from fetch_data import fetch_and_store, LOCK_ID
from benchmarks.baseline import fixture
from routes.stations import router


@pytest.fixture
def database(tmp_path):
    # Fast local unit tests use isolated SQLite; PostgreSQL suite uses its own schema.
    if os.getenv("TEST_POSTGRES") == "1":
        from uuid import uuid4
        schema = "test_fuellytics_" + uuid4().hex
        engine = create_engine(os.environ["DATABASE_URL"])
        with engine.begin() as conn:
            conn.execute(text('CREATE SCHEMA "' + schema + '"'))
        engine = engine.execution_options(schema_translate_map={None: schema})
    else:
        schema = None
        engine = create_engine("sqlite:///" + str(tmp_path / "test.db"))
    Base.metadata.create_all(engine)
    yield engine
    if schema:
        with engine.begin() as conn:
            conn.execute(text('DROP SCHEMA "' + schema + '" CASCADE'))
    engine.dispose()


def count(engine, model):
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(model))


def test_repeat_is_idempotent_and_history_immutable(database):
    data = fixture(2)
    assert fetch_and_store(source=data, bind=database)["history_insert_count"] == 12
    assert fetch_and_store(source=data, bind=database)["history_insert_count"] == 0
    assert count(database, Prix) == 12
    assert count(database, Rupture) == 2
    assert count(database, StationFuelCurrent) == 12
    data["features"][0]["properties"]["e10_prix"] = 1.659
    data["features"][0]["properties"]["e10_maj"] = "2026-10-25T08:00:00Z"
    assert fetch_and_store(source=data, bind=database)["history_insert_count"] == 1
    assert count(database, Prix) == 13


def test_missing_prices_preserve_offering_repair_history_and_keep_unknown_visible(database):
    data = fixture(3)
    props = data['features'][0]['properties']
    props.pop('e10_rupture_debut', None)
    props.pop('e10_rupture_type', None)
    fetch_and_store(source=data, bind=database)
    # Reproduce the earlier importer erasing the offering when a price vanished.
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id == 1).values(is_sold=False))
    for feature in data['features']:
        feature['properties']['sp98_prix'] = None
        feature['properties']['sp98_maj'] = None
    # A definitive rupture must take priority over historical sales.
    data['features'][1]['properties'].update(sp98_rupture_debut='2026-10-23T08:00:00Z', sp98_rupture_type='definitive')
    # New station with no historical sales remains excluded for this fuel.
    import copy
    new = copy.deepcopy(data['features'][2])
    new['properties']['id'] = '4'
    data['features'].append(new)
    fetch_and_store(source=data, bind=database)
    assert fetch_and_store(source=data, bind=database)['history_insert_count'] == 0
    app = FastAPI()
    app.include_router(router)
    def session():
        with Session(database) as db:
            yield db
    app.dependency_overrides[get_db] = session
    client = TestClient(app)
    params=dict(x_min=2,y_min=48,x_max=3,y_max=49,fuel='SP98')
    assert client.get('/stations', params=params).json() == []
    result = client.get('/stations', params={**params,'hide_ruptures':False}).json()
    assert {r['id'] for r in result} == {1, 3}
    for row in result:
        assert row['is_sold'] and not row['available']
        assert row['price'] is None and row['rupture_type'] is None
        assert row['availability_state'] == 'unknown'
        assert row['freshness'] == 'fresh'
    fuel = next(f for f in client.get('/stations/1').json()['fuels'] if f['fuel'] == 'SP98')
    assert fuel['last_known_price'] > 0
    assert fuel['price'] is None


def test_rupture_disappearance_and_replacement(database):
    data = fixture(2)
    fetch_and_store(source=data, bind=database)
    props = data["features"][0]["properties"]
    del props["e10_rupture_debut"], props["e10_rupture_type"]
    data["features"][1]["properties"]["e10_rupture_type"] = "definitive"
    fetch_and_store(source=data, bind=database)
    with Session(database) as db:
        assert db.scalar(select(StationFuelCurrent.is_available).where(StationFuelCurrent.station_id == 1, StationFuelCurrent.fuel_type == "E10"))
        assert not db.scalar(select(StationFuelCurrent.is_sold).where(StationFuelCurrent.station_id == 2, StationFuelCurrent.fuel_type == "E10"))
        assert len(db.scalars(select(Rupture).where(Rupture.fin.is_(None))).all()) == 1
        assert len(db.scalars(select(Rupture).where(Rupture.fin.is_not(None))).all()) == 2


def test_malformed_station_cannot_close_existing_rupture(database):
    data = fixture(2)
    fetch_and_store(source=data, bind=database)
    data["features"][0]["geometry"] = None
    result = fetch_and_store(source=data, bind=database)
    assert result["error_count"] == 1 and result["status"] == "partial"
    with Session(database) as db:
        assert len(db.scalars(select(Rupture).where(Rupture.fin.is_(None))).all()) == 2


def test_explicit_closed_rupture_deduplicated(database):
    data = fixture(1)
    data["features"][0]["properties"]["e10_rupture_fin"] = "2026-10-24T12:00:00Z"
    fetch_and_store(source=data, bind=database)
    fetch_and_store(source=data, bind=database)
    assert count(database, Rupture) == 1
    with Session(database) as db:
        assert db.scalar(select(Rupture.fin)) is not None


def test_database_failure_rolls_back_entire_snapshot(database):
    fetch_and_store(source=fixture(1), bind=database)
    with patch("fetch_data.apply_snapshot", side_effect=RuntimeError("simulated DB failure")):
        with pytest.raises(RuntimeError):
            fetch_and_store(source=fixture(2), bind=database)
    assert count(database, Station) == 1
    with Session(database) as db:
        assert db.scalar(select(SyncRun.status).order_by(SyncRun.id.desc())) == "failed"


def test_invalid_feed_retains_snapshot_and_records_failure(database):
    fetch_and_store(source=fixture(2), bind=database)
    with pytest.raises(ValueError):
        fetch_and_store(source={"type": "FeatureCollection", "features": []}, bind=database)
    assert count(database, Station) == 2
    with Session(database) as db:
        assert db.scalar(select(SyncRun.status).order_by(SyncRun.id.desc())) == "failed"


def test_display_enrichment_preserved(database):
    data = fixture(1)
    fetch_and_store(source=data, bind=database)
    with database.begin() as conn:
        conn.execute(update(Station).values(latitude=48.123, location_source="osm", brand_name="Test"))
    fetch_and_store(source=data, bind=database)
    with Session(database) as db:
        station = db.get(Station, 1)
        assert station.latitude == 48.123 and station.official_latitude == 48.85
        assert station.brand_name == "Test" and station.location_source == "osm"


def test_fixed_number_of_selects(database):
    statements = []
    def listener(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().startswith("SELECT"):
            statements.append(statement)
    event.listen(database, "before_cursor_execute", listener)
    fetch_and_store(source=fixture(30), bind=database)
    assert len([s for s in statements if "pg_advisory" not in s and "pg_try_advisory" not in s]) == 3


def test_missing_price_history_recovery_is_one_bulk_query(database):
    data = fixture(50)
    fetch_and_store(source=data, bind=database)
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).values(is_sold=False))
    for feature in data['features']:
        feature['properties'].update(sp98_prix=None, sp98_maj=None)
    statements = []
    def listener(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().startswith('SELECT') and 'pg_advisory' not in statement and 'pg_try_advisory' not in statement:
            statements.append(statement)
    event.listen(database, 'before_cursor_execute', listener)
    try:
        fetch_and_store(source=data, bind=database)
    finally:
        event.remove(database, 'before_cursor_execute', listener)
    assert len(statements) == 4  # Three existing reads and one distinct history read.


def test_legacy_map_and_history_contract(database):
    fetch_and_store(source=fixture(2), bind=database)
    app = FastAPI()
    app.include_router(router)
    def session():
        with Session(database) as db:
            yield db
    app.dependency_overrides[get_db] = session
    client = TestClient(app)
    result = client.get("/stations/", params=dict(x_min=2, x_max=3, y_min=48, y_max=49, fuel="SP95"))
    assert result.status_code == 200
    row = result.json()[0]
    assert {key: row[key] for key in ("id", "latitude", "longitude", "prix")} == {"id": 1, "latitude": 48.85, "longitude": 2.35, "prix": 1.799}
    assert client.get("/stations/", params=dict(x_min=3, x_max=4, y_min=48, y_max=49, fuel="SP95")).json() == []
    detail = client.get("/stations/1/history").json()
    assert detail["station"]["ville"] == "Paris"
    assert detail["station"]["prix_actuels"]["SP95"] == 1.799


def test_no_network_or_ddl_on_application_import():
    with patch("requests.Session.request", side_effect=AssertionError("Unexpected HTTP")), \
         patch("requests.get", side_effect=AssertionError("Unexpected HTTP")), \
         patch.object(Base.metadata, "create_all", side_effect=AssertionError("Unexpected DDL")):
        import main
        assert not hasattr(main, "scheduler")


def test_health(database):
    from health import database_health
    assert database_health(database)["stale"]
    fetch_and_store(source=fixture(1), bind=database)
    assert database_health(database)["status"] == "ok"


def test_recap_uses_current_available_prices(database, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from sqlalchemy.orm import sessionmaker
    from routes import recap
    import json
    fetch_and_store(source=fixture(2), bind=database)
    monkeypatch.setattr(recap, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(recap, "SessionLocal", sessionmaker(database))
    recap.calculate_zones()
    available = json.loads((tmp_path / "SP95.json").read_text(encoding="utf-8"))
    assert available["france"]["station_count"] == 2
    assert available["france"]["avg_price"][-1] == 1.799
    unavailable = json.loads((tmp_path / "E10.json").read_text(encoding="utf-8"))
    # Ruptured fuel cannot contribute to today's average.
    assert unavailable.get("france", {}).get("cheapest_ville") is None


def test_migration_roundtrip(tmp_path, monkeypatch):
    import db
    engine = create_engine("sqlite:///" + str(tmp_path / "migrate.db"))
    monkeypatch.setattr(db, "engine", engine)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    fetch_and_store(source=fixture(1), bind=engine)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    assert count(engine, Station) == 0
    engine.dispose()


@pytest.mark.skipif(os.getenv("TEST_POSTGRES") != "1", reason="requires PostgreSQL")
def test_advisory_lock_skips_concurrent_sync(database):
    with database.connect() as conn:
        assert conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID})
        conn.commit()
        try:
            assert fetch_and_store(source=fixture(1), bind=database)["status"] == "skipped_locked"
            assert count(database, Station) == 0
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
            conn.commit()
