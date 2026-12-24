import json
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update, select
from benchmarks.baseline import fixture
from fetch_data import fetch_and_store
from models import Station, StationFuelCurrent
from tests.test_data_path import database
from tests.test_station_api import client_for, PARAMS
from map_stats import price_class


def test_zone_stats_current_and_names_do_not_collide(database, tmp_path, monkeypatch):
    from routes import recap
    from sqlalchemy.orm import sessionmaker
    import map_stats
    fetch_and_store(source=fixture(3), bind=database)
    with database.begin() as conn:
        conn.execute(update(Station).values(region="Paris", departement="Paris"))
    monkeypatch.setattr(recap, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(recap, "SessionLocal", sessionmaker(database))
    monkeypatch.setattr(map_stats, "DATA_DIR", tmp_path)
    recap.calculate_zones()
    app = FastAPI()
    app.include_router(recap.router)
    client = TestClient(app)
    for level in ("region", "departement"):
        result = client.get('/map/zones', params=dict(zone_type=level, fuel='sp95'))
        assert result.status_code == 200
        data = result.json()
        assert data['zones'][0]['station_count'] == 3
        assert data['zones'][0]['median_price'] == 1.799
        assert data['zones'][0]['min_price'] == 1.799
        assert data['zones'][0]['name'] == 'Paris'
        assert not data['stale']
        assert result.headers['Cache-Control'] == 'public, max-age=30'
    assert client.get('/map/zones', params=dict(fuel='E10')).json()['zones'] == []
    assert client.get('/map/zones', params=dict(fuel='bad')).status_code == 422
    assert client.get('/map/zones', params=dict(zone_type='national')).status_code == 422
    # Existing overview contract still present.
    assert client.get('/recap', params=dict(fuel='SP95')).json()['station_count'] == 3
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.fuel_type == 'SP95').values(price_updated_at=datetime(2000,1,1,tzinfo=timezone.utc)))
    recap.calculate_zones()
    assert client.get('/map/zones', params=dict(fuel='SP95')).json()['zones'][0]['outdated_price_count'] == 3


def test_comparison_uses_department_snapshot_and_not_viewport(database, tmp_path, monkeypatch):
    import map_stats
    data = fixture(3)
    for feature in data['features']:
        feature['properties']['sp95_maj'] = datetime.now(timezone.utc).isoformat()
    fetch_and_store(source=data, bind=database)
    with database.connect() as conn:
        seen = conn.scalar(select(StationFuelCurrent.source_seen_at).limit(1))
    stamp = seen.replace(tzinfo=timezone.utc)
    monkeypatch.setattr(map_stats, 'DATA_DIR', tmp_path)
    def publish(watermark):
        (tmp_path/'SP95.json').write_text(json.dumps({'_meta': {'source_seen_at': watermark.isoformat()},
            'map_zones': {'departement': {'Paris': {'station_count': 100, 'median_price': 1.899}}}}))
    publish(stamp)
    client = client_for(database)
    first = client.get('/stations', params=PARAMS).json()[0]
    second = client.get('/stations', params={**PARAMS, 'x_min':2.3}).json()[0]
    assert first['comparison_class'] == second['comparison_class'] == 'cheap'
    assert first['comparison_median'] == 1.899
    assert first['comparison_basis'] == 'department_median'
    # A not-yet-rebuilt aggregate must not classify newly committed prices.
    publish(stamp-timedelta(minutes=1))
    assert client.get('/stations', params=PARAMS).json()[0]['comparison_basis'] is None


def test_missing_aggregate_does_not_trigger_station_download(tmp_path, monkeypatch):
    import map_stats
    from routes.recap import router
    monkeypatch.setattr(map_stats, 'DATA_DIR', tmp_path)
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get('/map/zones').status_code == 503


def test_price_comparison_thresholds():
    assert price_class(1.97,2.) == 'cheap'
    assert price_class(2.03,2.) == 'expensive'
    assert price_class(2.001,2.) == 'normal'
    assert price_class(None,2.) == 'normal'


def test_old_availability_does_not_erase_last_known_price_comparison():
    from types import SimpleNamespace
    from map_stats import station_comparison
    seen = datetime.now(timezone.utc)-timedelta(hours=2)
    row = SimpleNamespace(is_available=True, price=1.8, source_seen_at=seen)
    recap = {'_meta': {'source_seen_at': seen.isoformat()},
             'map_zones': {'departement': {'Paris': {'station_count': 20, 'median_price': 1.9}}}}
    status = {'freshness': 'stale', 'data_stale': True, 'price_stale': False}
    assert station_comparison(recap, 'Paris', row, status)['comparison_class'] == 'cheap'
    status['price_stale'] = True
    assert station_comparison(recap, 'Paris', row, status)['comparison_basis'] is None
