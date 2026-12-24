"""Explicit nearby cost comparisons: POST coordinates, no persistence/analytics."""
from collections import OrderedDict, deque
import math
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictInt, field_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from db import get_db
from fuel_data import FUELS, fuel_status, price_alert_eligible
from models import Station, StationFuelCurrent
from station_opening import opening_status
import routing
from trip_cost import calculate_cost

router = APIRouter(prefix='/trips', tags=['trip costs'])
_requests, _rate_lock = OrderedDict(), Lock()


class Comparison(BaseModel):
    latitude: FiniteFloat = Field(ge=-85, le=85)
    longitude: FiniteFloat = Field(ge=-180, le=180)
    fuel: str
    consumption: FiniteFloat = Field(gt=0, le=50)
    liters: FiniteFloat = Field(gt=0, le=200)
    radius_km: FiniteFloat = Field(ge=1, le=30, default=10)
    station_id: int = Field(gt=0)
    route_consent: bool = False

    @field_validator('fuel')
    @classmethod
    def supported_fuel(cls, value):
        if value.upper() not in FUELS:
            raise ValueError('Unsupported fuel')
        return value.upper()


class Corridor(BaseModel):
    model_config = ConfigDict(extra='forbid')
    fuel: str = Field(min_length=2, max_length=8)
    cells: list[tuple[StrictInt, StrictInt]] = Field(min_length=1, max_length=400)

    @field_validator('cells')
    @classmethod
    def valid_cells(cls, cells):
        if any(not (-720 <= x < 720 and -360 <= y < 360) for x, y in cells):
            raise ValueError('Invalid grid cell')
        return cells


def rate_limit(request):
    key, now = request.client.host if request.client else 'local', monotonic()
    with _rate_lock:
        bucket = _requests.setdefault(key, deque())
        while bucket and now-bucket[0] >= 60:
            bucket.popleft()
        if len(bucket) >= 12:
            raise HTTPException(429, 'Trop de calculs. Réessayez dans une minute.', headers={'Retry-After': '60'})
        bucket.append(now)
        _requests.move_to_end(key)
        while len(_requests) > 1024:
            _requests.popitem(last=False)


@router.get('/config')
def trip_configuration(response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return routing.config()


@router.post('/corridor')
def corridor(payload: Corridor, request: Request, response: Response, db: Session = Depends(get_db)):
    """Find current station prices within coarse quarter-degree cells."""
    fuel = payload.fuel.upper()
    if fuel not in FUELS:
        raise HTTPException(422, 'Carburant inconnu.')
    rate_limit(request)
    response.headers['Cache-Control'] = 'private, no-store'
    cells = [and_(Station.longitude >= x / 4, Station.longitude < (x + 1) / 4,
                  Station.latitude >= y / 4, Station.latitude < (y + 1) / 4)
             for x, y in sorted(set(payload.cells))]
    current = StationFuelCurrent
    query = select(Station.id, Station.latitude, Station.longitude, Station.brand_name,
                   Station.adresse, Station.ville, Station.cp, Station.opening_hours, Station.automate_24_24,
                   current).join(current, current.station_id == Station.id).where(
        or_(*cells), current.fuel_type == fuel, current.is_sold.is_(True),
        current.is_available.is_(True), current.rupture_type.is_(None), current.price > 0
    ).order_by(current.price, Station.id).limit(2501)
    try:
        rows = db.execute(query).all()
    except SQLAlchemyError:
        raise HTTPException(503, 'Stations momentanément indisponibles.') from None
    stations = []
    for row in rows[:2500]:
        status = fuel_status(row.StationFuelCurrent)
        if price_alert_eligible(status):
            stations.append({'id': row.id, 'lat': row.latitude, 'lon': row.longitude,
                             'brand': row.brand_name, 'address': row.adresse,
                             'city': row.ville, **status, **opening_status(row)})
    return {'stations': stations, 'truncated': len(rows) > 2500}


@router.post('/compare')
def compare(payload: Comparison, request: Request, response: Response, db: Session = Depends(get_db)):
    rate_limit(request)
    response.headers['Cache-Control'] = 'no-store'
    lat_span = payload.radius_km/110.5
    lon_span = payload.radius_km/(110.5*max(.01, math.cos(math.radians(payload.latitude))))
    current = StationFuelCurrent
    base = select(Station.id, Station.latitude, Station.longitude, Station.brand_name, Station.adresse, Station.ville, current).join(
        current, current.station_id == Station.id).where(current.fuel_type == payload.fuel, current.is_sold.is_(True),
        current.is_available.is_(True), current.price > 0)
    query = base.where(Station.latitude.between(payload.latitude-lat_span, payload.latitude+lat_span),
                       Station.longitude.between(payload.longitude-lon_span, payload.longitude+lon_span))
    dx, dy = (Station.longitude-payload.longitude)*math.cos(math.radians(payload.latitude)), Station.latitude-payload.latitude
    try:
        rows = db.execute(query.order_by(dx*dx+dy*dy, Station.id).limit(301)).all()
        truncated, rows = len(rows) > 300, rows[:300]
        if payload.station_id not in {row.id for row in rows}:
            target = db.execute(base.where(Station.id == payload.station_id)).first()
            if target:
                rows.append(target)
    except SQLAlchemyError:
        # Do not log SQL parameters containing the requested departure point.
        raise HTTPException(503, 'Comparaison momentanément indisponible.') from None
    stations = []
    for row in rows:
        status = fuel_status(row.StationFuelCurrent)
        if not all(value is not None and math.isfinite(value) for value in (row.latitude, row.longitude, status['price'])):
            continue
        km = routing.direct_km(payload.latitude, payload.longitude, row.latitude, row.longitude)
        if km <= payload.radius_km and not status['price_stale']:
            stations.append({'id': row.id, 'brand': row.brand_name or 'Station-service', 'address': row.adresse,
                'city': row.ville, 'lat': row.latitude, 'lon': row.longitude, 'direct_km': km, **status})
    target = next((s for s in stations if s['id'] == payload.station_id), None)
    if target is None:
        raise HTTPException(409, 'Station hors du rayon choisi, carburant indisponible ou prix trop ancien pour comparer.')
    nearest = min(stations, key=lambda s: (s['direct_km'], s['id']))
    cheapest = min(stations, key=lambda s: (s['price'], s['direct_km'], s['id']))
    provisional = sorted(stations, key=lambda s: (payload.liters*s['price']+2*s['direct_km']/100*payload.consumption*nearest['price'], s['id']))
    shortlist = list({s['id']: s for s in [target, nearest, cheapest, *provisional]}.values())[:5]
    db.rollback()  # Release the read snapshot before pure legacy arithmetic.
    trips, mode, warning = routing.round_trips((payload.latitude, payload.longitude), shortlist, payload.route_consent)
    reference = min(shortlist, key=lambda s: (trips[s['id']]['round_trip_km'], s['id']))
    results = []
    for station in shortlist:
        trip = trips[station['id']]
        results.append({**station, 'round_trip_km': round(trip['round_trip_km'], 3),
            'duration_minutes': round(trip['duration_minutes'], 1) if trip['duration_minutes'] is not None else None,
            **calculate_cost(payload.liters, payload.consumption, station['price'], reference['price'],
                             trip['round_trip_km'], trips[reference['id']]['round_trip_km'])})
    by_id = {s['id']: s for s in results}
    return {'mode': mode, 'warning': warning, 'round_trip': True, 'fuel': payload.fuel,
        'liters': payload.liters, 'consumption': payload.consumption, 'candidate_count': len(stations),
        'compared_count': len(results), 'truncated': truncated, 'data_stale': any(s['data_stale'] for s in results),
        'reference': by_id[reference['id']], 'selected': by_id[target['id']],
        'rankings': {'pump': by_id[cheapest['id']], 'nearest': by_id[reference['id']],
                     'total': min(results, key=lambda s: (s['total_cost'], s['round_trip_km'], s['id']))}}
