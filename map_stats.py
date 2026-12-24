"""Small cached views over atomically published recap data; no HTTP-time SQL."""
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
from fuel_data import utc

DATA_DIR = Path("static/recap")


@lru_cache(maxsize=12)
def _read(path, modified, size):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def recap_for(fuel):
    path = Path(DATA_DIR) / (fuel.upper() + ".json")
    try:
        stat = path.stat()
        return _read(str(path), stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError):
        return {}


def parse_time(value):
    try:
        return utc(datetime.fromisoformat(value.replace("Z", "+00:00"))) if value else None
    except (TypeError, ValueError, AttributeError):
        return None


def price_class(price, median):
    if price is None or median is None:
        return "normal"
    difference = round(price - median, 3)
    return "cheap" if difference <= -.03 else "expensive" if difference >= .03 else "normal"


def station_comparison(recap, department, current, status):
    empty = dict(comparison_class="normal", comparison_median=None, comparison_basis=None)
    meta = recap.get("_meta", {})
    observed = parse_time(meta.get("source_seen_at"))
    # Old availability observations retain their warning, but do not erase a
    # valid price comparison from the same committed aggregate snapshot.
    if not current.is_available or status.get("price_stale", status["freshness"] == "stale") or not observed or observed < utc(current.source_seen_at):
        return empty
    stats = recap.get("map_zones", {}).get("departement", {}).get(department, {})
    median = stats.get("median_price")
    if median is None or stats.get("station_count", 0) < 3:
        return empty
    return dict(comparison_class=price_class(current.price, median), comparison_median=median, comparison_basis="department_median")


def aggregate_response(fuel, zone_type):
    recap = recap_for(fuel)
    meta, zones = recap.get("_meta", {}), recap.get("map_zones")
    if not isinstance(zones, dict):
        return None
    observed = parse_time(meta.get("source_seen_at"))
    stale = observed is None or (datetime.now(timezone.utc)-observed).total_seconds() > int(os.getenv("SYNC_STALE_SECONDS", "3600"))
    median = zones.get("france", {}).get("median_price")
    return {"fuel": fuel, "zone_type": zone_type, "updated_at": meta.get("source_seen_at"),
            "calculated_at": meta.get("calculated_at"), "stale": stale,
            "reference_median": median, "zones": [{**stats, "name": name,
                "comparison_class": price_class(stats.get("avg_price"), median)}
                for name, stats in zones.get(zone_type, {}).items()]}
