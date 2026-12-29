"""Count successful HTML deliveries by day/category only; no cookie, IP or user agent."""
from datetime import datetime
import logging
import os

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from audience_models import PageDelivery
from product_metrics import PARIS

PAGES = ("map", "overview", "about", "city")
DAILY_BROWSER = "daily_browser"


def enabled():
    explicit = os.getenv("PAGE_DELIVERY_COUNTS")
    if explicit is not None:
        return explicit.lower() == "true"
    # RobCore can supply a PostgreSQL DSN and HTTPS origin without ENVIRONMENT.
    return os.getenv("ENVIRONMENT") == "production" or (
        os.getenv("PUBLIC_BASE_URL", "").startswith("https://") and
        os.getenv("DATABASE_URL", "").startswith("postgresql"))


def schedule(background, db, page):
    bind = db.get_bind()
    if usable(bind) and page in PAGES:
        background.add_task(record, bind, page, datetime.now(PARIS).date())


def usable(bind):
    return enabled() and (bind.dialect.name == 'postgresql' or os.getenv('PAGE_DELIVERY_COUNTS') == 'true')


def browser_enabled():
    return enabled() and os.getenv('DAILY_BROWSER_COUNTS','true').lower() == 'true'


def record(bind, page, day):
    if page not in (*PAGES, DAILY_BROWSER):
        return False
    try:
        # Atomic increment, safe across multiple worker processes.
        if bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        with Session(bind) as db:
            stmt = insert(PageDelivery).values(day=day, page=page, count=1)
            db.execute(stmt.on_conflict_do_update(index_elements=["day","page"], set_={"count":PageDelivery.count+1}))
            db.commit()
        return True
    except SQLAlchemyError:
        # Failure must never block the public web response; no raw request or credentials logged.
        logging.getLogger("fuellytics.audience").warning("page_delivery_count_unavailable")
        return False


def summarize(db, first, last):
    rows = db.execute(select(PageDelivery.page, func.sum(PageDelivery.count)).where(
        PageDelivery.day >= first, PageDelivery.day <= last, PageDelivery.page.in_(PAGES)).group_by(PageDelivery.page)).all()
    counts = dict(rows)
    series = db.execute(select(PageDelivery.day, func.sum(PageDelivery.count)).where(
        PageDelivery.day >= first, PageDelivery.day <= last, PageDelivery.page.in_(PAGES)).group_by(PageDelivery.day).order_by(PageDelivery.day)).all()
    available_since = db.scalar(select(func.min(PageDelivery.day)).where(PageDelivery.page.in_(PAGES)))
    browser_rows = db.execute(select(PageDelivery.day, PageDelivery.count).where(PageDelivery.page == DAILY_BROWSER, PageDelivery.day >= first, PageDelivery.day <= last).order_by(PageDelivery.day)).all()
    browsers_since = db.scalar(select(func.min(PageDelivery.day)).where(PageDelivery.page == DAILY_BROWSER))
    return {"enabled": enabled(), "available_since": available_since.isoformat() if available_since else None,
            "total": sum(counts.values()), "pages": {page: counts.get(page,0) for page in PAGES},
            "daily": [{"day": day.isoformat(), "count": n} for day,n in series],
            "daily_browsers": {"enabled": browser_enabled(), "available_since": browsers_since.isoformat() if browsers_since else None,
                "total": sum(n for _,n in browser_rows),
                "daily": [{"day": day.isoformat(), "count": n} for day,n in browser_rows]}}
