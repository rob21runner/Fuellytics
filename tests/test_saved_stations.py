from sqlalchemy import event, update

from benchmarks.baseline import fixture
from fetch_data import fetch_and_store
from models import StationFuelCurrent
from tests.test_data_path import database
from tests.test_station_api import client_for


def test_saved_list_is_one_query_and_keeps_unavailable_fuels(database):
    fetch_and_store(source=fixture(3), bind=database)
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(
            StationFuelCurrent.station_id == 2,
            StationFuelCurrent.fuel_type == 'E10').values(
                is_sold=False, is_available=False, price=None, rupture_type='definitive'))
        conn.execute(StationFuelCurrent.__table__.delete().where(
            StationFuelCurrent.station_id == 3, StationFuelCurrent.fuel_type == 'E10'))
    queries=[]
    def capture(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith('SELECT'):
            queries.append(statement)
    event.listen(database, 'before_cursor_execute', capture)
    try:
        response=client_for(database).get('/stations/saved', params=[
            ('fuel','e10'),('ids',3),('ids',1),('ids',2),('ids',1),('ids',999)])
    finally:
        event.remove(database,'before_cursor_execute',capture)
    assert response.status_code == 200 and len(queries) == 1
    assert response.headers['Cache-Control'] == 'private, no-store'
    rows={row['id']:row for row in response.json()}
    assert set(rows) == {1,2,3}
    assert rows[1]['rupture_type'] == 'temporaire' and not rows[1]['available']
    assert rows[2]['rupture_type'] == 'definitive' and not rows[2]['is_sold']
    assert rows[3]['price'] is None and rows[3]['is_sold'] is None
    assert all(row['address']=='Test' and row['city']=='Paris' and row['fuel']=='E10' for row in rows.values())
    assert all('opening_state' in row for row in rows.values())


def test_saved_list_refresh_and_limits(database):
    fetch_and_store(source=fixture(1), bind=database)
    client=client_for(database)
    params={'ids':1,'fuel':'SP95'}
    assert client.get('/stations/saved',params=params).json()[0]['price'] == 1.799
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(
            StationFuelCurrent.station_id==1,StationFuelCurrent.fuel_type=='SP95').values(price=1.829))
    assert client.get('/stations/saved',params=params).json()[0]['price'] == 1.829
    assert client.get('/stations/saved',params={'ids':999,'fuel':'SP95'}).json() == []
    for bad in ({'fuel':'SP95'}, {'fuel':'diesel','ids':1}, {'fuel':'E10','ids':0},
                {'fuel':'E10','ids':-1}, {'fuel':'E10','ids':2**63},
                {'fuel':'E10','ids':'1,2'}, {'fuel':'E10','ids':list(range(1,52))}):
        assert client.get('/stations/saved',params=bad).status_code == 422


def test_saved_list_returns_server_alert_eligibility(database):
    from datetime import datetime, timezone, timedelta
    fetch_and_store(source=fixture(2), bind=database)
    now=datetime.now(timezone.utc)
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).values(price_updated_at=now,source_seen_at=now))
    client=client_for(database)
    rows={r['id']:r for r in client.get('/stations/saved',params={'ids':[1,2],'fuel':'E10'}).json()}
    assert not rows[1]['price_alert_eligible']  # In rupture despite a price below a threshold.
    rows=client.get('/stations/saved',params={'ids':[1,2],'fuel':'SP95'}).json()
    assert all(r['price_alert_eligible'] for r in rows)
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id==1).values(price_updated_at=now-timedelta(days=8)))
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id==2).values(source_seen_at=now-timedelta(hours=2)))
    rows=client.get('/stations/saved',params={'ids':[1,2],'fuel':'SP95'}).json()
    assert all(not r['price_alert_eligible'] for r in rows)


def test_old_ad_network_is_not_loaded_by_map():
    from pathlib import Path
    template=(Path(__file__).resolve().parents[1]/'templates/index.html').read_text(encoding='utf-8')
    assert 'adsbygoogle' not in template and 'pagead2.googlesyndication' not in template
