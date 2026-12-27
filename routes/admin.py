from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from datetime import date, datetime, timezone, timedelta
from collections import defaultdict
import os
import secrets

from db import get_db
from models import Interaction, Station, StationReport, StationFuelCurrent, SyncRun, EnrichmentRun
import logger
from product_metrics import period_bounds, summarize

router = APIRouter(prefix="/api/admin", tags=["admin"])

security = HTTPBasic()
admin_users = os.getenv("ADMIN_USERS", "").split(",")
admin_passwords = os.getenv("ADMIN_PASSWORDS", "").split(",")
attempts_by_ip = defaultdict(list)
MAX_ATTEMPTS = 5
BLOCK_DURATION = timedelta(minutes=5)
recent_success_by_ip = {}

def get_client_ip(request: Request) -> str:
    return request.client.host

def check_admin(credentials: HTTPBasicCredentials = Depends(security), request: Request = None):
    referer = request.headers.get("referer", "")
    moderation = request.url.path.startswith(("/admin/reports", "/api/admin/reports", "/api/admin/product"))
    log_attempt = not moderation and "/admin" not in referer
    ip = get_client_ip(request)
    now = datetime.now(timezone.utc)
    expire_time = timedelta(minutes=30)

    for old_ip in list(recent_success_by_ip.keys()):
        if now - recent_success_by_ip[old_ip] > expire_time:
            del recent_success_by_ip[old_ip]

    attempts_by_ip[ip] = [t for t in attempts_by_ip[ip] if now - t < BLOCK_DURATION]

    if len(attempts_by_ip[ip]) >= MAX_ATTEMPTS:
        if log_attempt:
            logger.log_admin_attempt(ip, len(attempts_by_ip[ip]), False)
        raise HTTPException(
            status_code=403,
            detail="Trop de tentatives. Réessayez plus tard.",
        )
    expected_password = next((password for username, password in zip(admin_users, admin_passwords)
                              if username and username == credentials.username), "")
    if not expected_password or not secrets.compare_digest(credentials.password, expected_password):
        attempts_by_ip[ip].append(now)
        if log_attempt:
            logger.log_admin_attempt(ip, len(attempts_by_ip[ip]), False)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, headers={"WWW-Authenticate": "Basic"})

    if ip in recent_success_by_ip:
        return credentials.username

    if log_attempt:
        logger.log_admin_attempt(ip, len(attempts_by_ip[ip]), True)
    recent_success_by_ip[ip] = now
    return credentials.username

@router.get("/data")
def get_raw_data(
    from_: date = Query(..., alias="from"),
    to_: date = Query(..., alias="to"),
    db: Session = Depends(get_db),
    _: str = Depends(check_admin)
):
    from_dt, to_dt = admin_period(from_, to_)
    # Product metrics have their own aggregate endpoint and carry no raw events to the UI.
    from routes.track import PRODUCT_EVENTS

    interactions = db.query(Interaction).filter(
        Interaction.timestamp >= from_dt.replace(tzinfo=None),
        Interaction.timestamp < to_dt.replace(tzinfo=None),
        Interaction.type.not_in(PRODUCT_EVENTS)
    ).all()

    return [
        {
            "user_id": i.user_id,
            "type": i.type,
            "page": i.page,
            "timestamp": i.timestamp.isoformat(),
            "data": i.data
        } for i in interactions
    ]


def admin_period(first, last):
    try:
        return period_bounds(first, last)
    except (ValueError, OverflowError) as error:
        raise HTTPException(422, str(error)) from None


@router.get("/product")
def product_stats(from_: date = Query(..., alias="from"), to_: date = Query(..., alias="to"),
                  db: Session = Depends(get_db), _: str = Depends(check_admin)):
    return summarize(db, *admin_period(from_, to_))


def _iso(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).isoformat() if value.tzinfo is None else value.isoformat()


def _duration_ms(start, end):
    return int(max(0, (end - start).total_seconds()) * 1000) if start and end else None


@router.get("/overview")
def operations_overview(db: Session = Depends(get_db), _: str = Depends(check_admin)):
    """Read-only operational aggregates. Do not return visitor data or raw exception messages."""
    total, branded, corrected = db.execute(select(
        func.count(Station.id),
        func.count(Station.id).filter(Station.brand_name.is_not(None), Station.brand_name != ""),
        func.count(Station.id).filter(Station.location_source.is_not(None), Station.location_source != "government",
                                     Station.latitude.is_not(None), Station.longitude.is_not(None))
    )).one()
    available, interrupted = db.execute(select(
        func.count(func.distinct(StationFuelCurrent.station_id)).filter(StationFuelCurrent.is_available.is_(True)),
        func.count(func.distinct(StationFuelCurrent.station_id)).filter(
            StationFuelCurrent.is_sold.is_(True), StationFuelCurrent.is_available.is_(False),
            StationFuelCurrent.rupture_type.is_not(None))
    )).one()
    states = dict(db.execute(select(StationReport.state, func.count()).group_by(StationReport.state)).all())
    kinds = dict(db.execute(select(StationReport.kind, func.count()).where(StationReport.state == "pending")
                            .group_by(StationReport.kind)).all())
    sync = db.scalar(select(SyncRun).order_by(SyncRun.started_at.desc(), SyncRun.id.desc()).limit(1))
    successful_at = db.scalar(select(func.max(SyncRun.finished_at)).where(SyncRun.status == "success"))
    enrichment = db.scalar(select(EnrichmentRun).order_by(EnrichmentRun.started_at.desc(), EnrichmentRun.id.desc()).limit(1))
    now = datetime.now(timezone.utc)
    age = max(0, (now - (successful_at.replace(tzinfo=timezone.utc) if successful_at.tzinfo is None else successful_at))
              .total_seconds()) if successful_at else None
    threshold = int(os.getenv("SYNC_STALE_SECONDS", "3600"))
    return {
        "checked_at": now.isoformat(),
        "stations": {"total": total, "branded": branded, "corrected_locations": corrected,
                     "available": available, "interrupted": interrupted},
        "reports": {"pending": states.get("pending", 0), "verified": states.get("verified", 0),
                    "dismissed": states.get("dismissed", 0), "pending_by_kind": kinds},
        "sync": {"status": sync.status if sync else None,
                 "last_success_at": _iso(successful_at), "age_seconds": age,
                 "stale": age is None or age > threshold,
                 "started_at": _iso(sync.started_at) if sync else None,
                 "finished_at": _iso(sync.finished_at) if sync else None,
                 "duration_ms": _duration_ms(sync.started_at, sync.finished_at) if sync else None,
                 "station_count": sync.station_count if sync else None,
                 "price_count": sync.price_count if sync else None,
                 "rupture_count": sync.rupture_count if sync else None,
                 "error_count": sync.error_count if sync else None},
        "enrichment": {"status": enrichment.status if enrichment else None,
                       "finished_at": _iso(enrichment.finished_at) if enrichment else None,
                       "applied_count": enrichment.applied_count if enrichment else None},
    }
