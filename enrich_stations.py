"""Offline conservative OSM matching. Separate job from government fuel sync."""
import argparse
import bz2
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
import tempfile
import unicodedata

import requests
from sqlalchemy import select, update, text, values, column, case, and_, or_, BigInteger, Float, String, Boolean
from db import engine, lock_station_writes
from fetch_data import batches
from models import Station, EnrichmentRun, EnrichmentMatch

SOURCE_URL = "https://osmose.openstreetmap.fr/export/osm_opendata/Prix%20des%20carburants%20en%20France-Analyser_Merge_Fuel_FR.byOSM.csv.bz2"
SOURCE_PAGE = "https://www.data.gouv.fr/datasets/stations-service-1"
LOCK_ID = 384759211
RADIUS_M = 100
MIN_CONFIDENCE = .90
# This is a sanity bound on an explicit identity join, never a spatial match
# radius. References can recover a name without authorizing a map correction.
MAX_REFERENCE_NAME_DISTANCE_M = 2000


@dataclass(frozen=True)
class Candidate:
    object_id: str
    lat: float
    lon: float
    refs: frozenset
    brand: str | None
    postcode: str
    street: str
    house: str


def label(value):
    value = str(value or "").strip()
    return value[:200] if value and value.casefold() not in ("no", "none", "unknown") and not value.startswith("DELETE TAG ") else None


def make_candidate(kind, identity, lat, lon, tags):
    if not isinstance(tags, dict):
        raise ValueError("Invalid OSM tags")
    kind = {"N": "node", "W": "way", "R": "relation"}.get(kind, kind)
    if kind not in ("node", "way", "relation") or int(identity) <= 0 or tags.get("amenity") != "fuel":
        raise ValueError("Not a genuine OSM fuel object")
    if tags.get("disused") in ("yes", "true", "1") or tags.get("disused:amenity") == "fuel" or tags.get("closed:amenity") == "fuel":
        raise ValueError("Inactive OSM object")
    lat, lon = float(lat), float(lon)
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90 < lat < 90 or not -180 <= lon <= 180:
        raise ValueError("Invalid OSM coordinates")
    refs = frozenset(int(r) for r in re.split(r"[;,\s]+", tags.get("ref:FR:prix-carburants", "")) if r.isdigit())
    return Candidate(f"{kind}/{int(identity)}", lat, lon, refs,
                     label(tags.get("brand")) or label(tags.get("name")),
                     str(tags.get("addr:postcode") or ""), str(tags.get("addr:street") or ""), str(tags.get("addr:housenumber") or ""))


def load_candidates(raw):
    decoded = bz2.decompress(raw) if raw.startswith(b"BZh") else raw
    candidates, excluded, seen, duplicate_ids = [], 0, set(), set()
    if decoded.lstrip().startswith(b"{"):
        data = json.loads(decoded)
        if not isinstance(data.get("elements"), list):
            raise ValueError("Expected an OSM elements extract")
        rows = data["elements"]
        def extract(row):
            if not isinstance(row, dict):
                raise ValueError("Invalid OSM element")
            center = row.get("center", row)
            return make_candidate(row["type"], row["id"], center["lat"], center["lon"], row.get("tags", {}))
    else:
        reader = csv.DictReader(io.StringIO(decoded.decode("utf-8-sig")))
        if not {"osm_id", "osm_type", "lat", "lon", "amenity"}.issubset(reader.fieldnames or []):
            raise ValueError("Missing OSM extract columns")
        rows = reader
        def extract(row):
            # Osmose merges official fallback rows into its export: they must
            # never be mistaken for independent OSM evidence.
            if row.get("osmose") in ("opendata", "osm~opendata"):
                raise ValueError("Government fallback only")
            return make_candidate(row["osm_type"], row["osm_id"], row["lat"], row["lon"], row)
    for row in rows:
        try:
            candidate = extract(row)
            if candidate.object_id in seen:
                duplicate_ids.add(candidate.object_id)
                raise ValueError("Duplicate OSM object")
            seen.add(candidate.object_id)
            candidates.append(candidate)
        except (KeyError, TypeError, ValueError, OverflowError):
            excluded += 1
    excluded += sum(c.object_id in duplicate_ids for c in candidates)
    candidates = [c for c in candidates if c.object_id not in duplicate_ids]
    if not candidates:
        raise ValueError("No usable OSM fuel objects")
    return candidates, excluded


def distance(lat1, lon1, lat2, lon2):
    a, b = math.radians(lat1), math.radians(lat2)
    h = math.sin((b-a)/2)**2 + math.cos(a)*math.cos(b)*math.sin(math.radians(lon2-lon1)/2)**2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(h)))


def words(value):
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().upper()
    value = re.sub(r"\bRN\s*(\d+)", r"ROUTE NATIONALE \1", value)
    return set(re.findall(r"[A-Z0-9]+", value)) - {"RUE", "AVENUE", "BOULEVARD", "DE", "LA", "LE", "DES", "DU"}


class SpatialIndex:
    step = .002
    def __init__(self, candidates):
        self.cells = defaultdict(list)
        for c in candidates:
            self.cells[self.cell(c.lat, c.lon)].append(c)

    def cell(self, lat, lon):
        return math.floor(lat/self.step), math.floor(lon/self.step)

    def nearby(self, lat, lon):
        y, x = self.cell(lat, lon)
        dx = math.ceil(RADIUS_M / (111000 * self.step * max(.01, math.cos(math.radians(lat))))) + 1
        for yy in range(y-2, y+3):
            for xx in range(x-dx, x+dx+1):
                for c in self.cells.get((yy, xx), ()):
                    meters = distance(lat, lon, c.lat, c.lon)
                    if meters <= RADIUS_M:
                        yield c, meters


def choose(station, index):
    empty = dict(station_id=station.id, osm_object_id=None, candidate_brand=None, latitude=None,
                 longitude=None, confidence=0., distance_m=None, signals=[], decision="unmatched")
    lat, lon = station.official_latitude, station.official_longitude
    if lat is None or lon is None:
        return {**empty, "decision": "missing_official_location"}
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90 < lat < 90 or not -180 <= lon <= 180:
        return {**empty, "decision": "invalid_official_location"}
    options = []
    for c, meters in index.nearby(lat, lon):
        if c.refs and station.id not in c.refs:
            continue
        signals = ["within_100m"]
        score = .65 if meters <= 30 else .6 if meters <= 60 else .5
        if station.id in c.refs:
            score = .99
            signals.append("government_reference")
        else:
            if station.cp and c.postcode == station.cp:
                score += .1
                signals.append("postcode")
            road, official = words(c.street), words(station.adresse)
            if road and official and len(road & official) / max(len(road), len(official)) >= .75:
                score += .2
                signals.append("street")
            if c.house and re.search(r"\b" + re.escape(c.house) + r"\b", station.adresse or "", re.I):
                score += .05
                signals.append("house_number")
            score = min(.97, score)
        options.append(dict(station_id=station.id, osm_object_id=c.object_id, candidate_brand=c.brand,
            latitude=c.lat, longitude=c.lon, confidence=round(score, 3), distance_m=round(meters, 2),
            signals=signals, decision="matched" if score >= MIN_CONFIDENCE else "low_confidence"))
    if not options:
        return empty
    options.sort(key=lambda r: (-r["confidence"], r["distance_m"], r["osm_object_id"]))
    best = options[0]
    if len(options) > 1 and best["confidence"] - options[1]["confidence"] < .08:
        best["decision"] = "ambiguous"
    return best


def build_plan(stations, candidates):
    index = SpatialIndex(candidates)
    references = defaultdict(list)
    for candidate in candidates:
        for identity in candidate.refs:
            references[identity].append(candidate)
    plan = [choose(station, index) for station in stations]
    for station, row in zip(stations, plan):
        if row["decision"] not in ("unmatched", "low_confidence") or getattr(station, "brand_name", None):
            continue
        exact = references.get(station.id, [])
        if len(exact) != 1:
            continue
        candidate = exact[0]
        if candidate.refs != frozenset({station.id}) or not candidate.brand:
            continue
        if station.official_latitude is None or station.official_longitude is None:
            continue
        meters = distance(station.official_latitude, station.official_longitude, candidate.lat, candidate.lon)
        if not math.isfinite(meters) or not RADIUS_M < meters <= MAX_REFERENCE_NAME_DISTANCE_M:
            continue
        # Missing postcode is not contradictory evidence. An explicitly different
        # postcode is, even if the OSM government reference happens to agree.
        postcode, official = candidate.postcode.strip(), str(station.cp or "").strip()
        if postcode and official and postcode != official:
            continue
        row.update(osm_object_id=candidate.object_id, candidate_brand=candidate.brand,
            latitude=candidate.lat, longitude=candidate.lon, confidence=.98, distance_m=round(meters, 2),
            signals=["government_reference", "unique_reference", "name_only_no_position_change"], decision="matched_brand_only")
    claims = Counter(r["osm_object_id"] for r in plan if r["decision"] in ("matched", "matched_brand_only"))
    for row in plan:
        if row["decision"] in ("matched", "matched_brand_only") and claims[row["osm_object_id"]] > 1:
            row["decision"] = "ambiguous_shared_object"
    return plan


def update_statement(incoming):
    s = Station.__table__.c
    allowed_location = and_(incoming.location_eligible.is_(True),
                            or_(s.location_source.is_(None), s.location_source.in_(["government", "osm"])),
                            or_(s.location_confidence.is_(None), s.location_confidence <= incoming.confidence))
    allowed_brand = and_(incoming.brand.is_not(None),
        or_(incoming.location_eligible.is_(True), s.brand_name.is_(None), s.brand_name == ""),
        or_(s.brand_source.is_(None), s.brand_source == "osm", s.brand_source.like("osm:%")),
        or_(s.brand_confidence.is_(None), s.brand_confidence <= incoming.confidence))
    return update(Station.__table__).where(s.id == incoming.station_id,
        s.official_latitude == incoming.official_latitude, s.official_longitude == incoming.official_longitude,
        s.cp.is_not_distinct_from(incoming.postal_code), s.adresse.is_not_distinct_from(incoming.address),
        or_(allowed_location, allowed_brand)).values(
            latitude=case((allowed_location, incoming.latitude), else_=s.latitude),
            longitude=case((allowed_location, incoming.longitude), else_=s.longitude),
            location_source=case((allowed_location, "osm"), else_=s.location_source),
            location_confidence=case((allowed_location, incoming.confidence), else_=s.location_confidence),
            brand_name=case((allowed_brand, incoming.brand), else_=s.brand_name),
            brand_source=case((allowed_brand, incoming.source), else_=s.brand_source),
            brand_confidence=case((allowed_brand, incoming.confidence), else_=s.brand_confidence),
            brand_updated_at=case((allowed_brand, datetime.now(timezone.utc)), else_=s.brand_updated_at),
        ).returning(s.id)


def apply_plan(conn, stations, plan):
    lock_station_writes(conn)
    originals = {s.id: s for s in stations}
    chosen = [r for r in plan if r["decision"] in ("matched", "matched_brand_only")]
    columns = [column("station_id", BigInteger), column("official_latitude", Float), column("official_longitude", Float),
               column("latitude", Float), column("longitude", Float), column("confidence", Float),
               column("brand", String), column("source", String), column("postal_code", String), column("address", String),
               column("location_eligible", Boolean)]
    applied = set()
    for batch in batches(chosen, 250):
        data = [(r["station_id"], originals[r["station_id"]].official_latitude,
                 originals[r["station_id"]].official_longitude, r["latitude"], r["longitude"], r["confidence"],
                 r["candidate_brand"], "osm:" + r["osm_object_id"],
                 originals[r["station_id"]].cp, originals[r["station_id"]].adresse,
                 r["decision"] == "matched") for r in batch]
        if conn.dialect.name == "postgresql":
            incoming = values(*columns, name="incoming").data(data)
            applied.update(conn.execute(update_statement(incoming.c)).scalars())
        else:
            # SQLite is a test/development fallback; production uses set updates.
            from sqlalchemy import literal
            from types import SimpleNamespace
            for row in data:
                incoming = SimpleNamespace(**{c.name: literal(value, type_=c.type) for c, value in zip(columns, row)})
                applied.update(conn.execute(update_statement(incoming)).scalars())
    for row in chosen:
        row["decision"] = ("applied_brand_only" if row["decision"] == "matched_brand_only" else "applied") if row["station_id"] in applied else "protected_or_changed"
    return len(applied)


def enrich(path, *, apply=False, bind=None, source_url=None):
    raw = Path(path).read_bytes()
    candidates, excluded = load_candidates(raw)
    digest = hashlib.sha256(raw).hexdigest()
    bind = bind or engine
    with bind.connect() as conn:
        locked, run_id = False, None
        try:
            if apply and conn.dialect.name == "postgresql":
                locked = conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_ID})
                conn.commit()
                if not locked:
                    return {"status": "skipped_locked"}, []
            stations = conn.execute(select(Station.__table__)).all()
            conn.commit()
            plan = build_plan(stations, candidates)
            applied = 0
            if apply:
                run_id = conn.execute(EnrichmentRun.__table__.insert().values(started_at=datetime.now(timezone.utc),
                    status="running", source_sha256=digest, source_url=source_url).returning(EnrichmentRun.id)).scalar_one()
                conn.commit()
                with conn.begin():
                    applied = apply_plan(conn, stations, plan)
                    for batch in batches(plan):
                        conn.execute(EnrichmentMatch.__table__.insert(), [{"run_id": run_id, **r} for r in batch])
                    conn.execute(update(EnrichmentRun).where(EnrichmentRun.id == run_id).values(status="success",
                        finished_at=datetime.now(timezone.utc), source_count=len(candidates), excluded_count=excluded,
                        station_count=len(stations), applied_count=applied, decisions=dict(Counter(r["decision"] for r in plan))))
            return {"status": "success" if apply else "preview", "source_count": len(candidates), "excluded_count": excluded,
                    "source_sha256": digest, "station_count": len(stations), "applied_count": applied,
                    "decisions": dict(Counter(r["decision"] for r in plan))}, plan
        except Exception as exc:
            conn.rollback()
            if run_id is not None:
                conn.execute(update(EnrichmentRun).where(EnrichmentRun.id == run_id).values(status="failed",
                    finished_at=datetime.now(timezone.utc), error_summary=type(exc).__name__))
                conn.commit()
            raise
        finally:
            if locked:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_ID})
                conn.commit()


def download(path):
    # One small static extract; never queries Nominatim or Overpass.
    response = requests.get(SOURCE_URL, timeout=(10, 60))
    response.raise_for_status()
    load_candidates(response.content)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".osm-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(response.content)
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(".private/osm-fuel.csv.bz2"))
    parser.add_argument("--download", action="store_true", help="Fetch the fixed OSMose static export once")
    parser.add_argument("--apply", action="store_true", help="Apply accepted matches; default is preview only")
    parser.add_argument("--report", type=Path, default=Path(".private/enrichment-report.json"))
    args = parser.parse_args()
    if args.download:
        download(args.source)
    summary, matches = enrich(args.source, apply=args.apply, source_url=SOURCE_URL if args.download else None)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"summary": summary, "matches": matches}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary))
