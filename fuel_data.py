"""Shared fuel identifiers and API freshness rules."""
import os
import math
from datetime import datetime, timezone

FUELS = ("GAZOLE", "SP95", "E85", "GPLC", "E10", "SP98")
DISPLAY_NAMES = {"GAZOLE": "Gazole", "GPLC": "GPLc", **{f: f for f in FUELS if f not in ("GAZOLE", "GPLC")}}


def price_alert_eligible(status):
    """Only a current, available, distributed fuel can trigger a price alert."""
    price = status.get("price")
    return bool(status.get("is_sold") and status.get("available") and
                not status.get("rupture_type") and status.get("freshness") == "fresh" and
                price is not None and math.isfinite(price) and price > 0)


def utc(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def fuel_status(row, now=None):
    now = now or datetime.now(timezone.utc)
    seen, updated = utc(row.source_seen_at), utc(row.price_updated_at)
    data_stale = seen is None or (now - seen).total_seconds() > int(os.getenv("SYNC_STALE_SECONDS", "3600"))
    price_stale = updated is None or (now - updated).total_seconds() > int(os.getenv("PRICE_STALE_SECONDS", "604800"))
    return {"fuel": row.fuel_type, "price": row.price, "is_sold": row.is_sold,
            "available": row.is_available, "rupture_type": row.rupture_type,
            "availability_state": "not_sold" if not row.is_sold else "rupture" if row.rupture_type else "available" if row.is_available else "unknown",
            "rupture_started_at": utc(row.rupture_started_at), "price_updated_at": updated,
            "source_seen_at": seen, "data_stale": data_stale, "price_stale": price_stale,
            "freshness": "stale" if data_stale or (row.price is not None and price_stale) else "fresh"}
