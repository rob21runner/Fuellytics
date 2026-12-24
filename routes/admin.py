from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.orm import Session
from datetime import date, datetime, timezone, timedelta
from collections import defaultdict
import os
import secrets

from db import get_db
from models import Interaction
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
