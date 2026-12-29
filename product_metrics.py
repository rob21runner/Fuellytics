"""Counts for the admin dashboard. New events use bounded categorical fields."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, func, select

from fuel_data import DISPLAY_NAMES
from models import Interaction, Purchase

PARIS = ZoneInfo("Europe/Paris")


def period_bounds(first, last):
    if not 0 <= (last - first).days <= 365:
        raise ValueError("Choisissez une période de 366 jours maximum.")
    start = datetime.combine(first, time.min, tzinfo=PARIS).astimezone(timezone.utc)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=PARIS).astimezone(timezone.utc)
    return start, end


def summarize(db, start, end):
    # Legacy Interaction timestamps are stored as naive UTC. Purchase timestamps carry a timezone.
    event = Interaction
    window = (event.timestamp >= start.replace(tzinfo=None), event.timestamp < end.replace(tzinfo=None))
    view_id = event.data["viewId"].as_string()
    opens = select(event.user_id.label("user_id"), view_id.label("view_id")).where(
        *window, event.type == "stationOpen", view_id.is_not(None)).distinct().cte("station_opens")
    launches = select(event.user_id.label("user_id"), view_id.label("view_id")).where(
        *window, event.type == "navigationLaunch", view_id.is_not(None)).distinct().cte("navigation_launches")
    views, navigations = db.execute(select(func.count(), func.count(launches.c.view_id)).select_from(
        opens.outerjoin(launches, and_(launches.c.view_id == opens.c.view_id, launches.c.user_id == opens.c.user_id))
    )).one()

    dimension = {"fuelChange": "fuel", "comparisonResult": "result", "citySearch": "city",
                 "adImpression": "placement", "adClick": "placement", "checkoutStart": "mode"}
    # Group only allowlisted event fields, with a single scan for the small breakdowns.
    field = case({name: event.data[key].as_string() for name, key in dimension.items()}, value=event.type).label("event_value")
    rows = db.execute(select(event.type, field, func.count()).where(
        *window, event.type.in_([*dimension, "comparisonStart"])
    ).group_by(event.type, "event_value")).all()
    rates = {name: {} for name in dimension}
    comparisons = 0
    for kind, key, count in rows:
        if kind == "comparisonStart":
            comparisons = count
        elif isinstance(key, str):
            rates[kind][key] = count
    paid = dict(db.execute(select(Purchase.livemode, func.count()).where(
        Purchase.paid_at >= start, Purchase.paid_at < end
    ).group_by(Purchase.livemode)).all())
    city_ranking = sorted(rates["citySearch"].items(), key=lambda entry: (-entry[1], entry[0]))[:10]
    cities = {}
    if city_ranking:
        from routes.cities import catalog
        cities = catalog.read(db)[0]
    return {
        "station_views": views, "navigation_views": navigations,
        "comparison_starts": comparisons, "comparison_results": rates["comparisonResult"],
        "fuel_selections": [{"fuel": DISPLAY_NAMES[code], "count": n} for code, n in sorted(
            rates["fuelChange"].items(), key=lambda entry: (-entry[1], entry[0])) if code in DISPLAY_NAMES],
        "city_searches": [{"name": cities[slug].name if slug in cities else slug,
                           "department": cities[slug].department if slug in cities else "",
                           "count": count} for slug, count in city_ranking],
        "ad_impressions": {key: rates["adImpression"].get(key, 0) for key in ("splash", "station")},
        "ad_clicks": {key: rates["adClick"].get(key, 0) for key in ("splash", "station")},
        "checkout_starts": {key: rates["checkoutStart"].get(key, 0) for key in ("live", "test")},
        "paid_purchases": {"live": paid.get(True, 0), "test": paid.get(False, 0)},
    }
