import logging
import math
from datetime import datetime, timezone
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from db import get_db
from fuel_data import FUELS, DISPLAY_NAMES, fuel_status, utc, price_alert_eligible
from models import Station, StationFuelCurrent, Prix
from station_opening import opening_status
from station_services import SERVICE_GROUPS, has_service
from map_stats import recap_for, station_comparison
from station_seo import station_path

router = APIRouter(prefix="/stations", tags=["stations"])
log = logging.getLogger("fuellytics.stations")
MAX_BBOX_SPAN = 6
MAX_FILTER_SCAN = 4000


def map_query(x_min, y_min, x_max, y_max, fuel, hide_ruptures=True, limit=1000,
              include_address=False, open_now=False, service=None):
    current = StationFuelCurrent
    query = select(Station.id, Station.latitude, Station.longitude, Station.brand_name,
                   Station.location_confidence, Station.departement, current).join(current, current.station_id == Station.id).where(
        Station.longitude.between(x_min, x_max), Station.latitude.between(y_min, y_max),
        current.fuel_type == fuel, current.is_sold.is_(True))
    if hide_ruptures:
        query = query.where(current.is_available.is_(True), current.price.is_not(None), current.rupture_type.is_(None))
    if include_address:
        query = query.add_columns(Station.adresse, Station.ville)
    if include_address or open_now:
        query = query.add_columns(Station.cp, Station.opening_hours, Station.automate_24_24)
    if service:
        query = query.add_columns(Station.services_data)
    return query.order_by(Station.id).limit(limit + 1)


@router.get("")
@router.get("/", include_in_schema=False)
def get_stations(
    response: Response,
    x_min: float = Query(..., ge=-180, le=180),
    y_min: float = Query(..., ge=-90, le=90),
    x_max: float = Query(..., ge=-180, le=180),
    y_max: float = Query(..., ge=-90, le=90),
    fuel: str = Query(..., min_length=2, max_length=8),
    hide_ruptures: bool = True,
    limit: int = Query(1000, ge=1, le=2000),
    include_address: bool = False,
    open_now: bool = False,
    service: str | None = Query(None, min_length=1, max_length=16),
    db: Session = Depends(get_db),
):
    started = perf_counter()
    if not all(math.isfinite(v) for v in (x_min, y_min, x_max, y_max)) or x_min >= x_max or y_min >= y_max:
        raise HTTPException(422, "Bounding box must have finite, increasing coordinates")
    if x_max - x_min > MAX_BBOX_SPAN or y_max - y_min > MAX_BBOX_SPAN:
        raise HTTPException(422, "Bounding box too large; zoom in to load stations")
    fuel = fuel.upper()
    if fuel not in FUELS:
        raise HTTPException(422, "Unsupported fuel")
    if service is not None and service not in SERVICE_GROUPS:
        raise HTTPException(422, "Unsupported station service")
    scan_limit = MAX_FILTER_SCAN if open_now or service else limit
    tick = perf_counter()
    rows = db.execute(map_query(x_min, y_min, x_max, y_max, fuel, hide_ruptures, scan_limit,
                               include_address, open_now, service)).all()
    database_ms = (perf_counter() - tick) * 1000
    result = []
    recap = recap_for(fuel)
    truncated = len(rows) > scan_limit
    now = datetime.now(timezone.utc)
    for row in rows[:scan_limit]:
        if service and not has_service(row.services_data, service):
            continue
        opening = opening_status(row, now=now) if include_address or open_now else {}
        if open_now and opening["opening_state"] != "open":
            continue
        if len(result) == limit:
            truncated = True
            break
        current = row.StationFuelCurrent
        status = fuel_status(current, now=now)
        result.append({"id": row.id, "lat": row.latitude, "lon": row.longitude,
                       "latitude": row.latitude, "longitude": row.longitude, "prix": current.price,
                       "brand": row.brand_name, "location_confidence": row.location_confidence,
                       **status, **station_comparison(recap, row.departement, current, status), **opening,
                       **({"address": row.adresse, "city": row.ville} if include_address else {})})
    elapsed = (perf_counter() - started) * 1000
    response.headers["Cache-Control"] = "public, max-age=15"
    response.headers["Server-Timing"] = f"db;dur={database_ms:.2f}, app;dur={elapsed:.2f}"
    response.headers["X-Results-Truncated"] = str(truncated).lower()
    log.info("map fuel=%s rows=%d truncated=%s db_ms=%.2f app_ms=%.2f", fuel, len(result), truncated, database_ms, elapsed)
    return result


@router.get("/saved")
def saved_stations(response: Response,
                   ids: list[int] = Query(..., min_length=1, max_length=50),
                   fuel: str = Query(..., min_length=2, max_length=8),
                   db: Session = Depends(get_db)):
    """Refresh an explicit, bounded saved list in one committed SQL snapshot."""
    fuel = fuel.upper()
    if fuel not in FUELS or any(value <= 0 or value > 9223372036854775807 for value in ids):
        raise HTTPException(422, "Invalid fuel or station ID")
    current = StationFuelCurrent
    rows = db.execute(select(Station, current).outerjoin(current, and_(
        current.station_id == Station.id, current.fuel_type == fuel)).where(
        Station.id.in_(set(ids)))).all()
    # Saved selections are private browser preferences, never cache a shared list.
    response.headers["Cache-Control"] = "private, no-store"
    result = []
    for station, row in rows:
        status = fuel_status(row) if row is not None else {
            "fuel": fuel, "price": None, "available": False,
            "is_sold": None, "rupture_type": None}
        result.append({"id": station.id, "brand": station.brand_name,
             "address": station.adresse, "city": station.ville,
             "lat": station.latitude, "lon": station.longitude,
             **status, "price_alert_eligible": price_alert_eligible(status),
             **opening_status(station)})
    return result


def snapshot_rows(db, station_id, history_limit=None):
    # A single SQL statement gives identity, availability and history from one
    # committed PostgreSQL snapshot, including when a worker commits mid-request.
    history = select(Prix.station_id, Prix.carburant, Prix.valeur, Prix.date_maj,
                     func.row_number().over(partition_by=Prix.carburant,
                         order_by=(Prix.date_maj.desc(), Prix.id.desc())).label("position")).where(
                             Prix.station_id == station_id).subquery()
    match = [history.c.station_id == Station.id, history.c.carburant == StationFuelCurrent.fuel_type]
    if history_limit is not None:
        match.append(history.c.position <= history_limit)
    return db.execute(select(Station, StationFuelCurrent, history.c.valeur, history.c.date_maj).outerjoin(
        StationFuelCurrent, StationFuelCurrent.station_id == Station.id).outerjoin(history, and_(*match)).where(
            Station.id == station_id).order_by(StationFuelCurrent.fuel_type, history.c.date_maj, history.c.position.desc())).all()


def decode_snapshot(rows):
    station = rows[0].Station
    fuels, history = {}, {}
    for row in rows:
        current = row.StationFuelCurrent
        if current is None:
            continue
        fuels[current.fuel_type] = fuel_status(current)
        if row.date_maj is not None:
            history.setdefault(current.fuel_type, []).append({"date": utc(row.date_maj), "price": row.valeur})
            fuels[current.fuel_type].update(last_known_price=row.valeur, last_known_price_updated_at=utc(row.date_maj))
    return station, fuels, history


@router.get("/{station_id}/history")
def station_history(station_id: int, db: Session = Depends(get_db)):
    rows = snapshot_rows(db, station_id)
    if not rows:
        # Preserve the existing history endpoint's missing-station contract.
        return {"error": "Station not found"}
    station, fuels, history = decode_snapshot(rows)
    current_prices = {DISPLAY_NAMES[f]: row["price"] for f, row in fuels.items()
                      if row["is_sold"] and row["available"] and row["price"] is not None}
    return {"station": {"id": station.id, "ville": station.ville, "adresse": station.adresse,
                        "brand": station.brand_name, "brand_source": station.brand_source,
                        "location_source": station.location_source,
                        "services": station.services, "carburants": list(current_prices),
                        "prix_actuels": current_prices, "availability": fuels},
            "history": {DISPLAY_NAMES[f]: [{"date": row["date"].date(), "updated_at": row["date"], "valeur": row["price"]} for row in values]
                        for f, values in history.items()}}


@router.get("/{station_id}")
def station_detail(station_id: int, response: Response, db: Session = Depends(get_db)):
    started = perf_counter()
    rows = snapshot_rows(db, station_id, history_limit=12)
    if not rows:
        raise HTTPException(404, "Station not found")
    station, fuels, history = decode_snapshot(rows)
    response.headers["Cache-Control"] = "public, max-age=15"
    response.headers["Server-Timing"] = f"app;dur={(perf_counter() - started) * 1000:.2f}"
    return {"id": station.id, "seo_path": station_path(station), "brand": station.brand_name, "address": station.adresse,
            "brand_source": station.brand_source, "brand_confidence": station.brand_confidence,
            "brand_updated_at": utc(station.brand_updated_at),
            "postal_code": station.cp, "city": station.ville,
            "location": {"lat": station.latitude, "lon": station.longitude, "source": station.location_source,
                         "confidence": station.location_confidence,
                         "official_lat": station.official_latitude, "official_lon": station.official_longitude},
            "fuels": list(fuels.values()), "history": history, "services": station.services_data,
            "opening_hours": station.opening_hours, "automate_24_24": station.automate_24_24,
            **opening_status(station)}
