from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import math

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update
from sqlalchemy.orm import Session

from benchmarks.baseline import fixture
from db import get_db
from fetch_data import fetch_and_store
from models import Station, StationFuelCurrent
from routes import trips
import routing
from trip_cost import calculate_cost
from tests.test_data_path import database


def test_trip_formula_and_break_even():
    result=calculate_cost(30,6,1.7,1.8,20,4)
    assert result['pump_saving']==3
    assert result['trip_cost']==2.16
    assert result['detour_cost']==1.73
    assert result['net_saving']==1.27
    assert result['break_even_liters']==17.28
    assert result['total_cost']==53.16
    assert calculate_cost(30,6,1.8,1.8,4,4)['break_even_liters'] is None
    assert calculate_cost(30,6,1.9,1.8,20,4)['net_saving']<0
    for invalid in [math.nan,math.inf,-1,0]:
        with pytest.raises(ValueError):calculate_cost(invalid,6,1.8,1.9,10)


def test_online_providers_are_explicitly_client_side():
    assert routing.config() == {'enabled': True, 'provider': 'osrm', 'host': 'routing.openstreetmap.de',
                               'providers': ['osrm', 'ign'],
                               'self_hosted': False, 'client_side': True, 'max_stations': 5}


def test_legacy_comparison_never_sends_a_departure_to_an_external_server(monkeypatch):
    monkeypatch.setenv('ROUTING_OSRM_URL','https://routing.example')
    stations=[{'id':1,'direct_km':2},{'id':2,'direct_km':5}]
    with patch('requests.Session.request', side_effect=AssertionError('No server routing')) as request:
        result,mode,_=routing.round_trips((48,2),stations,False)
        assert mode=='straight_line' and result[1]['round_trip_km']==4
        result,mode,warning=routing.round_trips((48,2),stations,True)
        assert mode=='straight_line' and warning is None
        assert result[2]['round_trip_km']==10
        assert all(s['duration_minutes'] is None for s in result.values())
        request.assert_not_called()


def test_old_server_routing_environment_cannot_reenable_external_calls(monkeypatch):
    monkeypatch.setenv('ROUTING_OSRM_URL','http://127.0.0.1:55000')
    monkeypatch.setenv('ROUTING_SELF_HOSTED','1')
    assert routing.config()['client_side'] and not routing.config()['self_hosted']
    with patch('requests.Session.request',side_effect=AssertionError('No server routing')) as request:
        _,mode,_=routing.round_trips((48,2),[{'id':1,'direct_km':2}],False)
        request.assert_not_called()
    assert mode=='straight_line'


def client_for(database):
    app=FastAPI();app.include_router(trips.router)
    def session():
        with Session(database) as db:yield db
    app.dependency_overrides[get_db]=session
    trips._requests.clear()
    return TestClient(app)


PAYLOAD=dict(latitude=48.85,longitude=2.35,fuel='sp95',consumption=6,liters=30,radius_km=10,station_id=3)


def seed(database):
    data=fixture(3)
    for i,feature in enumerate(data['features']):
        feature['geometry']['coordinates']=[2.35+(i+1)*.01,48.85]
        feature['properties']['sp95_prix']=[1.9,1.7,1.8][i]
        feature['properties']['sp95_maj']=datetime.now(timezone.utc).isoformat()
    fetch_and_store(source=data,bind=database)


def test_corridor_batches_coarse_cells_and_uses_current_available_prices(database):
    seed(database)
    with database.begin() as conn:
        conn.execute(update(Station).where(Station.id == 1).values(latitude=49))
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id == 3).values(
            price_updated_at=datetime.now(timezone.utc) - timedelta(days=8)))
    client = client_for(database)
    queries = []
    def record(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith('SELECT'):
            queries.append(statement)
    with patch('requests.Session.request', side_effect=AssertionError('No server routing')):
        event.listen(database, 'before_cursor_execute', record)
        try:
            response = client.post('/trips/corridor', json={'cells': [[9, 195], [9, 195], [10, 195]], 'fuel': 'sp95'})
        finally:
            event.remove(database, 'before_cursor_execute', record)
    assert response.status_code == 200 and len(queries) == 1
    result = response.json()
    assert not result['truncated']
    assert [(row['id'], row['price']) for row in result['stations']] == [(2, 1.7)]
    assert result['stations'][0]['opening_state'] == 'unknown'
    assert response.headers['Cache-Control'] == 'private, no-store'
    assert client.post('/trips/corridor', json={'cells': [[9, 195]], 'fuel': 'E10'}).json()['stations'] == []
    for bad in ([], [[720, 195]], [[9.5, 195]], [[9, 195, 0]], [[9, 195]] * 401):
        assert client.post('/trips/corridor', json={'cells': bad, 'fuel': 'SP95'}).status_code == 422
    assert client.post('/trips/corridor', json={'cells': [[9, 195]], 'fuel': 'GPLc', 'start': [2, 48]}).status_code == 422


def test_nearby_ranking_fixed_query_count_authoritative_prices(database,monkeypatch):
    monkeypatch.delenv('ROUTING_OSRM_URL',raising=False)
    seed(database)
    client=client_for(database);queries=[]
    def record(conn,cursor,statement,parameters,context,many):
        if statement.lstrip().upper().startswith('SELECT'):queries.append(statement)
    event.listen(database,'before_cursor_execute',record)
    try:
        response=client.post('/trips/compare',json={**PAYLOAD,'target_price':.001,'reference_price':10000})
    finally:event.remove(database,'before_cursor_execute',record)
    assert response.status_code==200,response.text
    data=response.json()
    assert data['mode']=='straight_line'
    assert data['reference']['id']==1
    assert data['rankings']['pump']['id']==2
    assert data['rankings']['total']['id']==2
    assert data['selected']['price']==1.8
    assert data['selected']['duration_minutes'] is None
    assert len(queries)==1
    assert response.headers['Cache-Control']=='no-store'
    assert 'latitude' not in data and 'longitude' not in data


def test_comparison_rejects_rupture_old_price_and_invalid_parameters(database):
    seed(database);client=client_for(database)
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id==3).values(is_available=False,rupture_type='temporaire'))
    assert client.post('/trips/compare',json=PAYLOAD).status_code==409
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.station_id==3).values(is_available=True,price_updated_at=datetime.now(timezone.utc)-timedelta(days=8)))
    assert client.post('/trips/compare',json=PAYLOAD).status_code==409
    for extra in [{'consumption':0},{'liters':500},{'radius_km':50},{'latitude':90},{'fuel':'bad'}]:
        assert client.post('/trips/compare',json={**PAYLOAD,**extra}).status_code==422


def test_road_comparison_uses_return_leg_once(database):
    seed(database);client=client_for(database)
    routes={1:{'round_trip_km':2,'duration_minutes':5},2:{'round_trip_km':10,'duration_minutes':18},3:{'round_trip_km':6,'duration_minutes':12}}
    with patch('routing.round_trips',return_value=(routes,'road',None)) as route:
        data=client.post('/trips/compare',json={**PAYLOAD,'route_consent':True}).json()
    assert data['mode']=='road' and data['selected']['round_trip_km']==6
    assert data['selected']['duration_minutes']==12
    assert data['selected']['trip_cost']==.68
    assert route.call_args.args[2] is True


def test_public_config_and_rate_limit(database,monkeypatch):
    monkeypatch.delenv('ROUTING_OSRM_URL',raising=False)
    client=client_for(database)
    assert client.get('/trips/config').json()==routing.config()
    for _ in range(12):assert client.post('/trips/compare',json=PAYLOAD).status_code==409
    response=client.post('/trips/compare',json=PAYLOAD)
    assert response.status_code==429 and response.headers['Retry-After']=='60'


def test_shared_device_cost_fixtures():
    import json
    from pathlib import Path
    cases=json.loads((Path(__file__).parent/'fixtures/trip-cost-cases.json').read_text())
    for case in cases:
        assert calculate_cost(*case['inputs'])==case['expected']
