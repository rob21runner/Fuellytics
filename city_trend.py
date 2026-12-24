"""Comparable local trends reconstructed from official price observations."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from math import isfinite
import os
from statistics import mean

from sqlalchemy import and_, func, or_, select, tuple_

from fuel_data import fuel_status, price_alert_eligible, utc
from models import Prix, Rupture, Station, StationFuelCurrent
from station_opening import station_timezone


def observations(db, city, fuel, now=None):
    now = now or datetime.now(timezone.utc)
    zone = station_timezone(city.postcodes[0])
    today = now.astimezone(zone).date()
    days = [today - timedelta(days=value) for value in range(6, -1, -1)]
    # A previous day ends just before the next local midnight.
    daily_cutoffs = [
        datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
        - timedelta(microseconds=1) for day in days[:-1]
    ]
    periods = {"day": now - timedelta(hours=24), "week": now - timedelta(days=7)}
    max_age = min(timedelta(seconds=int(os.getenv("PRICE_STALE_SECONDS", "604800"))), timedelta(days=7))
    earliest = min(*daily_cutoffs, *periods.values()) - max_age
    current = StationFuelCurrent
    history = Prix
    rows = db.execute(select(current, history.date_maj, history.valeur).select_from(Station).join(
        current, and_(current.station_id == Station.id, current.fuel_type == fuel,
                      current.is_sold.is_(True), current.is_available.is_(True), current.rupture_type.is_(None))
    ).outerjoin(history, and_(history.station_id == Station.id, history.carburant == fuel,
                             history.date_maj >= earliest, history.date_maj <= now)).where(
        tuple_(Station.ville, Station.cp, func.coalesce(Station.departement, "")).in_(sorted(city.localities))
    ).order_by(current.station_id, history.date_maj, history.id)).all()
    latest, timestamps, prices = {}, defaultdict(list), defaultdict(list)
    for row, updated, price in rows:
        station = row.station_id
        if station not in latest:
            status = fuel_status(row, now=now)
            recent = price_alert_eligible(status) and now - max_age <= status["price_updated_at"] <= now
            latest[station] = status["price"] if recent else None
        if latest[station] is not None and updated and price is not None and isfinite(price) and price > 0:
            timestamps[station].append(utc(updated))
            prices[station].append(price)
    latest = {station: price for station, price in latest.items() if price is not None}
    ruptures = defaultdict(list)
    if latest:
        for station, start, end in db.execute(select(Rupture.station_id, Rupture.debut, Rupture.fin).where(
            Rupture.station_id.in_(latest), Rupture.carburant == fuel,
            Rupture.debut <= now, or_(Rupture.fin.is_(None), Rupture.fin >= earliest)
        )):
            ruptures[station].append((utc(start), utc(end)))

    def price_at(station, cutoff):
        updated = timestamps[station]
        index = bisect_right(updated, cutoff) - 1
        if index < 0 or cutoff - updated[index] > max_age:
            return None
        if any(start <= cutoff and (end is None or cutoff < end) for start, end in ruptures[station]):
            return None
        return prices[station][index]

    deltas = {}
    for name, cutoff in periods.items():
        differences = []
        for station, price in latest.items():
            earlier = price_at(station, cutoff)
            if earlier is not None:
                differences.append(price - earlier)
        change = round(mean(differences), 3) if differences else None
        deltas[name] = {"change": 0.0 if change == 0 else change, "stations": len(differences)}

    panel = []
    for station, price in latest.items():
        daily = [price_at(station, cutoff) for cutoff in daily_cutoffs]
        if all(value is not None for value in daily):
            panel.append(daily + [price])
    return {
        "periods": deltas,
        "chart_stations": len(panel),
        "daily": [{"date": day.isoformat(), "price": round(mean(values), 3)}
                  for day, values in zip(days, zip(*panel))],
    }
