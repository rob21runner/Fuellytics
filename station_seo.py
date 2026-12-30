"""Station canonical addresses, current-price indexing and bounded sitemap selection.

A single page per official station ID. The readable slug is descriptive only;
it never changes the identity resolved by the URL and older slugs redirect.
"""
import re
from datetime import datetime, timedelta, timezone
from math import isfinite
from unicodedata import normalize

from sqlalchemy import select
from fuel_data import FUELS, price_alert_eligible
from map_links import usable_location
from models import Station, StationFuelCurrent

PREFIX = "/station-service/"
MAX_ID = 9007199254740991
# Indexing must not oscillate during temporary ingestion outages. The much
# shorter operational freshness (fuel_status/current_fresh) still labels prices.
SEO_SOURCE_DAYS = 7
SEO_PRICE_DAYS = 14
GENERIC_BRANDS = {"station-service", "station", "inconnu", "inconnue", "unknown", "sans-enseigne", "non-renseigne", "non-renseignee", "autre", "independant", "independante"}
PLACEHOLDERS = {"n-a", "sans-adresse", "adresse-non-renseignee", "non-renseigne", "non-renseignee", "inconnu", "inconnue", "unknown", "null", "none"}

def clean(value):
    return " ".join(str(value or "").split())

def slug(value):
    normalized = normalize("NFKD", clean(value).casefold().replace("œ", "oe").replace("æ", "ae"))
    return re.sub(r"[^a-z0-9]+", "-", normalized.encode("ascii", "ignore").decode()).strip("-")

def known_brand(station):
    value = clean(station.brand_name)
    return bool(slug(value) and slug(value) not in GENERIC_BRANDS)

def meaningful(value):
    key = slug(value)
    return bool(key and key not in PLACEHOLDERS)

def identity_complete(station):
    return (known_brand(station) and meaningful(station.adresse) and meaningful(station.ville)
            and bool(re.fullmatch(r"[0-9]{5}", clean(station.cp)))
            and usable_location(station.latitude, station.longitude))

def station_path(station):
    # Slug may change if enrichment corrects the name; numeric ID remains stable.
    name = slug(station.brand_name) if known_brand(station) else "station-service"
    words = "-".join(filter(None, (name, slug(station.ville), slug(station.cp))))
    return f"{PREFIX}{station.id}/{words[:120].rstrip('-') or 'station'}"

def station_id(raw):
    if not re.fullmatch(r"[0-9]{1,16}", raw):
        return None
    value = int(raw)
    return value if 0 < value <= MAX_ID else None

def current_fresh(status, now):
    # A future source date is not a recent usable observation.
    dates = (status["source_seen_at"], status["price_updated_at"])
    return price_alert_eligible(status) and all(value is not None and value <= now for value in dates)

def useful_observation(status, now):
    price = status.get("price")
    seen, updated = status["source_seen_at"], status["price_updated_at"]
    return (status["is_sold"] and price is not None and isfinite(price) and price > 0
            and seen is not None and now - timedelta(days=SEO_SOURCE_DAYS) <= seen <= now
            and updated is not None and now - timedelta(days=SEO_PRICE_DAYS) <= updated <= now)

def station_indexable(station, statuses, now):
    return identity_complete(station) and any(useful_observation(status, now) for status in statuses)

def station_sitemap_paths(db, now=None):
    """One bounded-field set query; no history queries or N+1 per station.

    Match useful_observation() and the identity rule exactly. A short-lived
    rupture does not remove a station with a recent declared fuel price.
    """
    now = now or datetime.now(timezone.utc)
    current = StationFuelCurrent
    query = select(
        Station.id, Station.brand_name, Station.ville, Station.cp, Station.adresse,
        Station.latitude, Station.longitude,
    ).join(current, current.station_id == Station.id).where(
        Station.id.between(1, MAX_ID),
        current.fuel_type.in_(FUELS), current.is_sold.is_(True), current.price > 0, current.price < float("inf"),
        current.source_seen_at.between(now - timedelta(days=SEO_SOURCE_DAYS), now),
        current.price_updated_at.between(now - timedelta(days=SEO_PRICE_DAYS), now),
    ).distinct().order_by(Station.id)
    return [station_path(row) for row in db.execute(query) if identity_complete(row)]
