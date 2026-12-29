from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from audience_counts import summarize, usable, record, DAILY_BROWSER, browser_enabled
from product_metrics import PARIS
from monetization import analytics_preference
from db import get_db
from routes.account import private, same_origin, cookie
from routes.admin import admin_period, check_admin

router = APIRouter(tags=["audience"])
DAY_COOKIE = "fuellytics_audience_day"
CHOICE_COOKIE = "fuellytics_audience_basic"


def basic_allowed(request):
    if request.headers.get("Sec-GPC") == "1" or request.headers.get("DNT") == "1":
        return False
    choice = request.cookies.get(CHOICE_COOKIE)
    if choice in ("on", "off"):
        return choice == "on"
    return analytics_preference(request) is not False


@router.post("/privacy/daily-audience", status_code=204)
def daily_audience(request: Request, response: Response, db: Session = Depends(get_db)):
    # Same date value for ALL browsers. No random ID, fingerprint or IP retained.
    same_origin(request)
    private(response)
    bind = db.get_bind()
    if not basic_allowed(request) or not usable(bind) or not browser_enabled():
        return
    now = datetime.now(PARIS)
    marker = now.date().isoformat()
    if request.cookies.get(DAY_COOKIE) == marker:
        return
    if not record(bind, DAILY_BROWSER, now.date()):
        return
    midnight = datetime.combine(now.date()+timedelta(days=1), datetime.min.time(), tzinfo=PARIS)
    seconds = max(1, int((midnight.astimezone(timezone.utc)-now.astimezone(timezone.utc)).total_seconds()))
    cookie(response, DAY_COOKIE, marker, seconds)



@router.get("/api/admin/page-deliveries")
def deliveries(response: Response, first: date = Query(..., alias="from"), last: date = Query(..., alias="to"),
               db: Session = Depends(get_db), _=Depends(check_admin)):
    private(response)
    admin_period(first,last)
    try:
        return summarize(db, first, last)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503,"Comptage des pages indisponible. Vérifiez les migrations 0011–0012.") from None
