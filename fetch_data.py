"""Dedicated feed job; never scheduled by the HTTP process."""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from sqlalchemy import select, update, text, bindparam, case, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from db import engine, lock_station_writes
from models import Station, Prix, Rupture, StationFuelCurrent, SyncRun
from fuel_data import FUELS

URL = "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/prix-des-carburants-en-france-flux-instantane-v2/exports/geojson"
LOCK_ID = 384759210


def timestamp(value):
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        from zoneinfo import ZoneInfo
        dt = dt.replace(tzinfo=ZoneInfo("Europe/Paris"))
    return dt.astimezone(timezone.utc)


def json_value(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def normalize(data, now):
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list) or not data["features"]:
        raise ValueError("Expected a nonempty GeoJSON FeatureCollection")
    stations, fuels, histories, ruptures, errors = {}, {}, {}, {}, []
    for feature in data["features"]:
        try:
            p = feature["properties"]
            sid = int(p["id"])
            if sid <= 0 or sid > 9223372036854775807 or sid in stations:
                raise ValueError("invalid or duplicate station ID")
            for field in ("cp", "ville", "adresse", "departement", "region", "pop"):
                if p.get(field) is not None and not isinstance(p[field], str):
                    raise ValueError("invalid station text field")
            lon, lat = map(float, feature["geometry"]["coordinates"][:2])
            if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError("invalid coordinates")
            station = dict(id=sid, latitude=lat, longitude=lon, official_latitude=lat, official_longitude=lon,
                cp=p.get("cp"), ville=p.get("ville"), adresse=p.get("adresse"),
                services=json.dumps(json_value(p.get("services")), ensure_ascii=False),
                horaires=json.dumps(json_value(p.get("horaires")), ensure_ascii=False),
                services_data=json_value(p.get("services")), opening_hours=json_value(p.get("horaires")),
                automate_24_24=p.get("horaires_automate_24_24") == "Oui", departement=p.get("departement"),
                region=p.get("region"), station_type=p.get("pop"), location_source="government", created_at=now, updated_at=now)
            local_fuels, local_histories, local_ruptures = {}, {}, {}
            for fuel in FUELS:
                f = fuel.lower()
                raw_price = p.get(f + "_prix")
                price = float(raw_price) if raw_price is not None else None
                maj = timestamp(p.get(f + "_maj"))
                if (price is None) != (maj is None) or (price is not None and (not math.isfinite(price) or not 0 < price < 20)):
                    raise ValueError("invalid price/timestamp pair")
                start, end = timestamp(p.get(f + "_rupture_debut")), timestamp(p.get(f + "_rupture_fin"))
                kind = p.get(f + "_rupture_type")
                if bool(start) != bool(kind) or (end and not start):
                    raise ValueError("incomplete rupture")
                active = bool(start and (end is None or end > now))
                definitive = active and str(kind).casefold() in ("definitive", "définitive")
                sold = (price is not None or active) and not definitive
                local_fuels[sid, fuel] = dict(station_id=sid, fuel_type=fuel, price=price, price_updated_at=maj,
                    is_sold=sold, is_available=sold and not active and price is not None,
                    rupture_type=kind if active else None, rupture_started_at=start if active else None, source_seen_at=now)
                if price is not None:
                    local_histories[sid, fuel] = dict(station_id=sid, carburant=fuel, valeur=price, date_maj=maj, releve_timestamp=now)
                if start:
                    local_ruptures[sid, fuel] = dict(station_id=sid, carburant=fuel, debut=start,
                        fin=None if active else end, type=kind, last_seen_at=now)
            stations[sid] = station
            fuels.update(local_fuels)
            histories.update(local_histories)
            ruptures.update(local_ruptures)
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            errors.append("Malformed station record")
    if not stations:
        raise ValueError("No valid stations in feed")
    return list(stations.values()), list(fuels.values()), list(histories.values()), ruptures, errors


def batches(rows, size=500):
    for offset in range(0, len(rows), size):
        yield rows[offset:offset + size]


def upsert(conn, table, rows, keys, *, ignore=False, excluded_columns=(), preserve_location=False):
    affected = 0
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    for batch in batches(rows):
        stmt = insert(table).values(batch)
        if ignore:
            stmt = stmt.on_conflict_do_nothing(index_elements=keys).returning(table.c.id)
        else:
            updates = {col: getattr(stmt.excluded, col) for col in batch[0] if col not in (*keys, *excluded_columns)}
            if preserve_location:
                # Evaluate provenance under the row's update lock, not from a
                # preloaded Python snapshot that an enrichment worker can change.
                official = or_(table.c.location_source.is_(None), table.c.location_source == "government")
                for col in ("latitude", "longitude", "location_source"):
                    updates[col] = case((official, getattr(stmt.excluded, col)), else_=table.c[col])
            stmt = stmt.on_conflict_do_update(index_elements=keys, set_=updates)
        result = conn.execute(stmt)
        affected += len(result.all()) if ignore else max(0, result.rowcount)
    return affected


def apply_snapshot(conn, normalized, now):
    lock_station_writes(conn)
    stations, fuels, histories, ruptures, errors = normalized
    old_stations = {r.id: r for r in conn.execute(select(Station.id, Station.location_source))}
    old_fuels = {(r.station_id, r.fuel_type): r for r in conn.execute(select(StationFuelCurrent.__table__))}
    # Missing prices are not proof that a previously offered fuel was removed.
    # One bulk history lookup also repairs rows imported before this distinction.
    unknown = [r for r in fuels if r["price"] is None and r["rupture_type"] is None]
    recover = {r["station_id"] for r in unknown if not old_fuels.get((r["station_id"], r["fuel_type"])) or not old_fuels[r["station_id"], r["fuel_type"]].is_sold}
    offered = set(conn.execute(select(Prix.station_id, Prix.carburant).where(Prix.station_id.in_(recover)).distinct()).all()) if recover else set()
    for row in unknown:
        key = row["station_id"], row["fuel_type"]
        old = old_fuels.get(key)
        row["is_sold"] = bool((old and old.is_sold) or key in offered)
    active = {(r.station_id, r.carburant): r for r in conn.execute(select(Rupture.__table__).where(Rupture.fin.is_(None)))}
    upsert(conn, Station.__table__, stations, ["id"], excluded_columns=("created_at",), preserve_location=True)
    changed = []
    for history in histories:
        old = old_fuels.get((history["station_id"], history["carburant"]))
        old_time = old.price_updated_at.replace(tzinfo=timezone.utc) if old and old.price_updated_at else None
        if old is None or old.price != history["valeur"] or old_time != history["date_maj"]:
            changed.append(history)
    upsert(conn, StationFuelCurrent.__table__, fuels, ["station_id", "fuel_type"])
    history_count = upsert(conn, Prix.__table__, changed, ["station_id", "carburant", "valeur", "date_maj"], ignore=True)
    valid_ids = {s["id"] for s in stations}
    close_rows = []
    for key, old in active.items():
        if key[0] not in valid_ids:
            continue
        incoming = ruptures.get(key)
        same = incoming and incoming["debut"] == old.debut.replace(tzinfo=timezone.utc) and incoming["type"] == old.type
        if not same or incoming["fin"] is not None:
            close_rows.append({"row_id": old.id, "end": incoming["fin"] if same else now})
    if close_rows:
        conn.execute(update(Rupture.__table__).where(Rupture.id == bindparam("row_id")).values(fin=bindparam("end"), last_seen_at=now), close_rows)
    upsert(conn, Rupture.__table__, list(ruptures.values()), ["station_id", "carburant", "debut", "type"])
    inserted = sum(s["id"] not in old_stations for s in stations)
    return dict(station_count=len(stations), price_count=len(histories), rupture_count=sum(r["fin"] is None for r in ruptures.values()),
        insert_count=inserted, update_count=len(stations) - inserted, error_count=len(errors),
        error_summary=f"{len(errors)} malformed station records skipped" if errors else None,
        source_updated_at=max((r["date_maj"] for r in histories), default=None)), history_count


def download():
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=0.5,
            status_forcelist=(429, 502, 503, 504), allowed_methods=("GET",), respect_retry_after_header=False)))
        response = session.get(URL, timeout=(10, 90))
        response.raise_for_status()
        return response.content


def fetch_and_store(*, source=None, bind=None):
    bind = bind or engine
    with bind.connect() as conn:
        locked, run_id = False, None
        start = datetime.now(timezone.utc)
        timings = dict(download_ms=0, parse_ms=0, database_ms=0)
        try:
            if conn.dialect.name == "postgresql":
                locked = conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID})
                conn.commit()
                if not locked:
                    conn.execute(SyncRun.__table__.insert().values(started_at=start, finished_at=start, status="skipped_locked"))
                    conn.commit()
                    return {"status": "skipped_locked"}
            run_id = conn.execute(SyncRun.__table__.insert().values(started_at=start, status="running").returning(SyncRun.id)).scalar_one()
            conn.commit()
            tick = perf_counter()
            raw = download() if source is None else source
            timings["download_ms"] = round((perf_counter() - tick) * 1000)
            tick = perf_counter()
            normalized = normalize(json.loads(raw) if isinstance(raw, (str, bytes)) else raw, start)
            timings["parse_ms"] = round((perf_counter() - tick) * 1000)
            tick = perf_counter()
            with conn.begin():
                counts, history_count = apply_snapshot(conn, normalized, start)
                timings["database_ms"] = round((perf_counter() - tick) * 1000)
                status = "partial" if counts["error_count"] else "success"
                conn.execute(update(SyncRun).where(SyncRun.id == run_id).values(**counts, **timings,
                    status=status, finished_at=datetime.now(timezone.utc)))
            return {"status": status, **counts, **timings, "history_insert_count": history_count}
        except Exception as exc:
            conn.rollback()
            if run_id is not None:
                conn.execute(update(SyncRun).where(SyncRun.id == run_id).values(status="failed", finished_at=datetime.now(timezone.utc),
                    error_count=1, error_summary=type(exc).__name__, **timings))
                conn.commit()
            raise
        finally:
            if locked:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
                conn.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path)
    parser.add_argument("--recap", action="store_true", help="Compatibility flag; recap now rebuilds by default")
    parser.add_argument("--skip-recap", action="store_true", help="Skip separate recap publication (isolated importer benchmarks)")
    parser.add_argument("--recap-only", action="store_true", help="Rebuild recap from committed data without downloading/importing")
    args = parser.parse_args()
    if args.recap_only:
        from routes.recap import calculate_zones
        calculate_zones()
        print(json.dumps({"status": "success", "recap": "rebuilt"}))
        raise SystemExit(0)
    result = fetch_and_store(source=args.source.read_bytes() if args.source else None)
    print(json.dumps(result, default=str))
    if not args.skip_recap and result["status"] in ("success", "partial"):
        from routes.recap import calculate_zones
        calculate_zones()
    if not args.source and not args.skip_recap and result["status"] == "success":
        from push_alerts import dispatch
        try:
            print(json.dumps({"notifications": dispatch(engine)}))
        except Exception as exc:
            print(json.dumps({"notifications": {"status": "failed", "error_type": type(exc).__name__}}))
