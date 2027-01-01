from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from moderator_accounts import ModeratorAccount, generated_password, hash_password, check_password, valid_username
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
_auth_lock = Lock()

def get_client_ip(request: Request) -> str:
    return request.client.host

def configured_admin(username):
    return next((password for name, password in zip(admin_users, admin_passwords)
                 if name and name == username and password), "")


def reserved_username(username):
    return any(username.lower() == name.lower() for name in admin_users if name)


def _authenticate(credentials, request, db=None):
    """The database credential path is explicitly enabled only on moderation routes."""
    referer = request.headers.get("referer", "")
    moderation = request.url.path.startswith(("/admin/reports", "/api/admin/reports", "/api/admin/product",
                                              "/admin/moderators", "/api/admin/moderators"))
    log_attempt = not moderation and "/admin" not in referer
    ip = get_client_ip(request)
    now = datetime.now(timezone.utc)
    expire_time = timedelta(minutes=30)
    # Bound legacy in-memory rate-limit state, including stale entries. The
    # credential itself is checked every time, so revocation is immediate.
    with _auth_lock:
        for old_ip in list(recent_success_by_ip):
            if now - recent_success_by_ip[old_ip] > expire_time:
                del recent_success_by_ip[old_ip]
        for old_ip in list(attempts_by_ip):
            attempts_by_ip[old_ip] = [t for t in attempts_by_ip[old_ip] if now - t < BLOCK_DURATION]
            if not attempts_by_ip[old_ip]:
                del attempts_by_ip[old_ip]
        if len(attempts_by_ip.get(ip, [])) >= MAX_ATTEMPTS:
            raise HTTPException(status_code=403, detail="Trop de tentatives. Réessayez plus tard.")

    username, password = credentials.username, credentials.password
    expected = configured_admin(username)
    administrator = bool(expected and secrets.compare_digest(password.encode("utf-8"), expected.encode("utf-8")))
    moderator = False
    if not administrator and db is not None and valid_username(username) and not reserved_username(username):
        try:
            account = db.scalar(select(ModeratorAccount).where(
                ModeratorAccount.username == username, ModeratorAccount.revoked_at.is_(None)
            ))
        except SQLAlchemyError:
            raise HTTPException(503, "Accès modérateur momentanément indisponible.") from None
        moderator = bool(account and check_password(password, account.password_hash))

    with _auth_lock:
        if not (administrator or moderator):
            if ip not in attempts_by_ip and len(attempts_by_ip) >= 4096:
                attempts_by_ip.pop(next(iter(attempts_by_ip)))
            attempts_by_ip[ip].append(now)
            count = len(attempts_by_ip[ip])
            authorized = False
        else:
            count = len(attempts_by_ip.get(ip, []))
            authorized = True
            if ip in recent_success_by_ip:
                return username
            if len(recent_success_by_ip) >= 4096:
                recent_success_by_ip.pop(next(iter(recent_success_by_ip)))
            recent_success_by_ip[ip] = now
    if log_attempt:
        logger.log_admin_attempt(ip, count, authorized)
    if not authorized:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, headers={"WWW-Authenticate": "Basic"})
    return username


def check_admin(request: Request, credentials: HTTPBasicCredentials = Depends(security)):
    # Never consult moderator credentials on an administrator-only endpoint.
    return _authenticate(credentials, request)


def check_moderator(request: Request, credentials: HTTPBasicCredentials = Depends(security),
                    db: Session = Depends(get_db)):
    return _authenticate(credentials, request, db)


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


@router.get("/station-regions")
def station_regions(from_: date = Query(..., alias="from"), to_: date = Query(..., alias="to"),
                    db: Session = Depends(get_db), _: str = Depends(check_admin)):
    from station_audience import summarize as summarize_regions
    return summarize_regions(db, *admin_period(from_, to_))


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

# The management page and its JSON endpoints are deliberately admin-only.
page_router = APIRouter(tags=["moderator access"])


@page_router.get("/admin/moderators", response_class=HTMLResponse)
def moderators_page(_: str = Depends(check_admin)):
    return (Path(__file__).resolve().parents[1] / "templates" / "moderators.html").read_text(encoding="utf-8")


class ModeratorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-z0-9][a-z0-9._-]{2,31}$")


class ModeratorMutation(BaseModel):
    model_config = ConfigDict(extra="forbid")


async def moderator_body(request, model):
    # Import locally; routes.account and routes.admin are loaded together.
    from routes.account import same_origin
    same_origin(request)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Format de demande invalide.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1024:
            raise HTTPException(413, "Demande trop longue.")
        body.extend(chunk)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Vérifiez les informations saisies.") from None


async def moderator_creation(request: Request):
    return await moderator_body(request, ModeratorCreate)


async def moderator_mutation(request: Request):
    return await moderator_body(request, ModeratorMutation)


def moderator_view(account):
    return dict(id=account.id, username=account.username, active=account.revoked_at is None,
                created_at=_iso(account.created_at), rotated_at=_iso(account.rotated_at),
                revoked_at=_iso(account.revoked_at))


@router.get("/moderators")
def moderators(db: Session = Depends(get_db), _: str = Depends(check_admin)):
    accounts = db.scalars(select(ModeratorAccount).order_by(
        ModeratorAccount.revoked_at.is_not(None), ModeratorAccount.created_at.desc()
    )).all()
    return [moderator_view(account) for account in accounts]


@router.post("/moderators", status_code=201)
def create_moderator(admin: str = Depends(check_admin), data: ModeratorCreate = Depends(moderator_creation),
                     db: Session = Depends(get_db)):
    if reserved_username(data.username):
        raise HTTPException(409, "Cet identifiant est réservé.")
    password = generated_password()
    account = ModeratorAccount(id=str(uuid4()), username=data.username, password_hash=hash_password(password),
                               created_at=datetime.now(timezone.utc), created_by=admin[:128])
    db.add(account)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Even revoked handles cannot be reused, preserving report attribution.
        raise HTTPException(409, "Cet identifiant a déjà été utilisé.") from None
    return {**moderator_view(account), "password": password}


def managed_moderator(db, account_id):
    account = db.scalar(select(ModeratorAccount).where(
        ModeratorAccount.id == str(account_id)).with_for_update())
    if not account:
        raise HTTPException(404, "Modérateur introuvable.")
    return account


@router.post("/moderators/{account_id}/rotate")
def rotate_moderator(account_id: UUID, _: str = Depends(check_admin),
                     _body: ModeratorMutation = Depends(moderator_mutation), db: Session = Depends(get_db)):
    account = managed_moderator(db, account_id)
    if account.revoked_at:
        raise HTTPException(409, "Cet accès a été révoqué.")
    password = generated_password()
    account.password_hash = hash_password(password)
    account.rotated_at = datetime.now(timezone.utc)
    db.commit()
    return {**moderator_view(account), "password": password}


@router.post("/moderators/{account_id}/revoke")
def revoke_moderator(account_id: UUID, _: str = Depends(check_admin),
                     _body: ModeratorMutation = Depends(moderator_mutation), db: Session = Depends(get_db)):
    account = managed_moderator(db, account_id)
    if not account.revoked_at:
        account.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return moderator_view(account)
