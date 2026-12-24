import copy
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import perf_counter
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update
from sqlalchemy.orm import Session
from benchmarks.baseline import fixture
from db import get_db
import fetch_data
from models import StationFuelCurrent, Station
from routes.stations import router
from tests.test_data_path import database

PARAMS = dict(x_min=2, x_max=3, y_min=48, y_max=49, fuel="SP95")


def client_for(engine):
    app = FastAPI()
    app.include_router(router)
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = session
    return TestClient(app)


def test_availability_and_definitive_exclusion(database):
    data = fixture(3)
    data["features"][1]["properties"]["e10_rupture_type"] = "definitive"
    p = data["features"][2]["properties"]
    del p["e10_rupture_type"], p["e10_rupture_debut"]
    fetch_data.fetch_and_store(source=data, bind=database)
    client = client_for(database)
    params = {**PARAMS, "fuel": "e10"}
    assert [row["id"] for row in client.get("/stations", params=params).json()] == [3]
    rows = client.get("/stations", params={**params, "hide_ruptures": False}).json()
    assert [row["id"] for row in rows] == [1, 3]
    assert rows[0]["available"] is False and rows[0]["rupture_type"] == "temporaire"
    assert client.get("/stations/", params=params).json() == client.get("/stations", params=params).json()


@pytest.mark.parametrize("params", [
    {"x_min": 3, "x_max": 2}, {"y_min": 49, "y_max": 49}, {"x_min": -181},
    {"y_max": 91}, {"x_min": "nan"}, {"y_min": "inf"}, {"x_max": 10},
    {"fuel": "diesel"}, {"limit": 0}, {"limit": 2001},
])
def test_map_validation(database, params):
    assert client_for(database).get("/stations", params={**PARAMS, **params}).status_code == 422


def test_map_limit_and_fixed_query_count(database):
    fetch_data.fetch_and_store(source=fixture(25), bind=database)
    statements = []
    def listener(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)
    event.listen(database, "before_cursor_execute", listener)
    try:
        client = client_for(database)
        result = client.get("/stations", params={**PARAMS, "limit": 5})
        assert len(result.json()) == 5
        assert result.headers["X-Results-Truncated"] == "true"
        assert "db;dur=" in result.headers["Server-Timing"]
        assert result.headers["Cache-Control"] == "public, max-age=15"
        assert len(statements) == 1
        statements.clear()
        rich = client.get('/stations', params={**PARAMS, 'include_address': True})
        assert rich.status_code == 200 and len(statements) == 1
        assert all('address' in row and 'city' in row for row in rich.json())
        assert all(row['opening_state']=='unknown' for row in rich.json())
        assert all('address' not in row for row in result.json())
        statements.clear()
        result = client.get("/stations/1")
        assert result.status_code == 200 and len(statements) == 1
        statements.clear()
        assert client.get("/stations/1/history").status_code == 200
        assert len(statements) == 1
    finally:
        event.remove(database, "before_cursor_execute", listener)


def test_detail_history_freshness_and_missing_station(database):
    data = fixture(1)
    for i in range(15):
        data["features"][0]["properties"]["sp95_prix"] = 1.7 + i / 1000
        fetch_data.fetch_and_store(source=data, bind=database)
    with database.begin() as conn:
        from datetime import datetime, timezone
        conn.execute(update(StationFuelCurrent).values(source_seen_at=datetime(2000, 1, 1, tzinfo=timezone.utc)))
    client = client_for(database)
    detail = client.get("/stations/1").json()
    assert detail["address"] == "Test"
    assert len(detail["history"]["SP95"]) == 12
    assert detail["history"]["SP95"][-1]["price"] == pytest.approx(1.714)
    assert len(detail["fuels"]) == 6
    assert all(f["data_stale"] and f["freshness"] == "stale" for f in detail["fuels"])
    e10 = next(f for f in detail["fuels"] if f["fuel"] == "E10")
    assert not e10["available"] and e10["rupture_started_at"]
    assert "E10" not in client.get("/stations/1/history").json()["station"]["prix_actuels"]
    assert client.get("/stations/999").status_code == 404
    assert client.get("/stations/999/history").json() == {"error": "Station not found"}


def test_open_closed_unknown_are_reported_for_comparisons_and_details(database):
    fetch_data.fetch_and_store(source=fixture(3), bind=database)
    hours = {'jour':[{'@id':str(i),'@ferme':'1'} for i in range(1,8)]}
    with database.begin() as conn:
        conn.execute(update(Station).where(Station.id.in_([1,2])).values(opening_hours=hours,automate_24_24=False))
        conn.execute(update(Station).where(Station.id==2).values(automate_24_24=True))
    client=client_for(database)
    rows=client.get('/stations',params={**PARAMS,'include_address':True}).json()
    assert {r['id']:r['opening_state'] for r in rows} == {1:'closed',2:'open',3:'unknown'}
    assert client.get('/stations/1').json()['opening_state']=='closed'
    assert client.get('/stations/2').json()['opening_label']=='Automate 24h/24'


def test_viewport_filters_combine_before_the_result_limit_in_one_query(database):
    fetch_data.fetch_and_store(source=fixture(5), bind=database)
    closed = {'jour': [{'@id': str(i), '@ferme': '1'} for i in range(1, 8)]}
    with database.begin() as conn:
        conn.execute(update(Station).where(Station.id == 1).values(
            opening_hours=closed, services_data={'service': 'Lavage automatique'}))
        conn.execute(update(Station).where(Station.id == 2).values(
            automate_24_24=True, services_data={'service': 'Boutique alimentaire'}))
        conn.execute(update(Station).where(Station.id == 3).values(
            automate_24_24=True, services_data={'service': ['Station de lavage', 'Toilettes publiques']}))
        conn.execute(update(Station).where(Station.id == 4).values(
            opening_hours=None, automate_24_24=False, services_data={'service': 'Lavage manuel'}))
        conn.execute(update(Station).where(Station.id == 5).values(
            automate_24_24=True, services_data={'service': 'Lavage automatique'}))
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id == 5,
            StationFuelCurrent.fuel_type == 'SP95').values(
                is_available=False, rupture_type='temporaire', price=None))
    client = client_for(database)
    queries = []
    def capture(conn, cursor, statement, params, context, many):
        if statement.lstrip().upper().startswith("SELECT"):
            queries.append(statement)
    event.listen(database, "before_cursor_execute", capture)
    try:
        result = client.get("/stations", params={**PARAMS, "open_now": True, "service": "lavage", "limit": 1})
    finally:
        event.remove(database, "before_cursor_execute", capture)
    assert result.status_code == 200 and len(queries) == 1
    assert result.headers["X-Results-Truncated"] == "false"
    [row] = result.json()
    assert row["id"] == 3 and row["opening_state"] == "open" and "services_data" not in row
    params = {**PARAMS, "service": "lavage"}
    assert [row["id"] for row in client.get("/stations", params=params).json()] == [1, 3, 4]
    assert [row["id"] for row in client.get("/stations", params={**params, "hide_ruptures": False}).json()] == [1, 3, 4, 5]
    assert client.get("/stations", params={**PARAMS, "service": "unknown"}).status_code == 422


@pytest.mark.parametrize("commit", [True, False])
def test_readers_see_committed_snapshot_during_import(database, commit):
    if database.dialect.name != "postgresql":
        pytest.skip("MVCC/independent writer transaction must be verified on PostgreSQL")
    old = fixture(2)
    fetch_data.fetch_and_store(source=old, bind=database)
    new = copy.deepcopy(old)
    for feature in new["features"]:
        feature["properties"]["ville"] = "Updated city"
        feature["properties"]["sp95_prix"] = 1.234
    staged, release = Event(), Event()
    original = fetch_data.apply_snapshot
    def hold_transaction(conn, normalized, now):
        result = original(conn, normalized, now)
        staged.set()
        if not release.wait(20):
            raise TimeoutError("Reader did not release writer")
        if not commit:
            raise RuntimeError("Simulated rollback after all writes")
        return result
    client = client_for(database)
    with ThreadPoolExecutor(max_workers=1) as pool, patch.object(fetch_data, "apply_snapshot", hold_transaction):
        writer = pool.submit(fetch_data.fetch_and_store, source=new, bind=database)
        try:
            assert staged.wait(15), "Importer did not reach its pre-commit gate"
            started = perf_counter()
            rows = client.get("/stations", params=PARAMS).json()
            detail = client.get("/stations/1").json()
            history = client.get("/stations/1/history").json()
            assert perf_counter() - started < 3, "Reads blocked behind uncommitted importer writes"
            assert len(rows) == 2 and all(r["price"] == 1.799 for r in rows)
            assert detail["city"] == "Paris"
            assert next(f for f in detail["fuels"] if f["fuel"] == "SP95")["price"] == 1.799
            assert history["station"]["prix_actuels"]["SP95"] == 1.799
        finally:
            release.set()
        if commit:
            assert writer.result(timeout=15)["status"] == "success"
        else:
            with pytest.raises(RuntimeError):
                writer.result(timeout=15)
    rows = client.get("/stations", params=PARAMS).json()
    detail = client.get("/stations/1").json()
    expected_price = 1.234 if commit else 1.799
    assert all(r["price"] == expected_price for r in rows)
    assert detail["city"] == ("Updated city" if commit else "Paris")
    assert next(f for f in detail["fuels"] if f["fuel"] == "SP95")["price"] == expected_price
