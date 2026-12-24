"""Operator-reviewed location corrections, separate from automatic OSM matching."""
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update

from db import engine, lock_station_writes
from enrich_stations import distance
from models import Station, EnrichmentRun, EnrichmentMatch


def reviewed_canopy(raw, station_id, object_id):
    """Require an exact government reference and a closed fuel-station footprint."""
    if not re.fullmatch(r'way/[1-9][0-9]*', object_id):
        raise ValueError('Expected an OSM way ID')
    elements = json.loads(raw)['elements']
    ways = [row for row in elements if row.get('type') == 'way' and str(row['id']) == object_id.split('/')[1]]
    if len(ways) != 1:
        raise ValueError('Expected exactly one reviewed OSM way')
    way = ways[0]
    tags = way.get('tags', {})
    refs = {value for value in re.split(r'[;,\s]+', tags.get('ref:FR:prix-carburants', '')) if value}
    if tags.get('amenity') != 'fuel' or refs != {str(station_id)}:
        raise ValueError('OSM identity does not uniquely match this government station')
    if tags.get('building') != 'roof' or tags.get('disused') == 'yes':
        raise ValueError('Expected an active fuel canopy')
    nodes = {row['id']: row for row in elements if row.get('type') == 'node'}
    identities = way['nodes']
    if len(identities) < 4 or identities[0] != identities[-1]:
        raise ValueError('Expected a closed canopy polygon')
    points = [(float(nodes[i]['lon']), float(nodes[i]['lat'])) for i in identities]
    if not all(math.isfinite(x) and math.isfinite(y) and -180 <= x <= 180 and -90 <= y <= 90 for x, y in points):
        raise ValueError('Invalid OSM coordinates')
    # Local origin avoids cancellation on small polygons in geographic degrees.
    ox, oy = points[0]
    local = [(x-ox, y-oy) for x, y in points]
    cross = [x*v-u*y for (x, y), (u, v) in zip(local, local[1:])]
    area2 = sum(cross)
    if abs(area2) < 1e-14:
        raise ValueError('Degenerate canopy polygon')
    lon = ox + sum((a[0]+b[0])*c for a, b, c in zip(local, local[1:], cross))/(3*area2)
    lat = oy + sum((a[1]+b[1])*c for a, b, c in zip(local, local[1:], cross))/(3*area2)
    hit = False
    for (x, y), (u, v) in zip(points, points[1:]):
        if (y > lat) != (v > lat) and lon < (u-x)*(lat-y)/(v-y)+x:
            hit = not hit
    if not hit:
        raise ValueError('Computed point is outside the canopy; manual review required')
    return lat, lon


def correct_location(source, station_id, object_id, reason, *, apply=False, bind=None):
    if not reason or not reason.strip():
        raise ValueError('A review reason is required')
    raw = Path(source).read_bytes()
    lat, lon = reviewed_canopy(raw, station_id, object_id)
    provenance = 'manual:osm:' + object_id
    with (bind or engine).begin() as conn:
        if apply:
            lock_station_writes(conn)
        station = conn.execute(select(Station.__table__).where(Station.id == station_id).with_for_update()).mappings().first()
        if station is None:
            raise ValueError('Station not found')
        previous = {'lat': station['latitude'], 'lon': station['longitude'], 'source': station['location_source']}
        result = {'station_id': station_id, 'previous': previous, 'location': {'lat': lat, 'lon': lon, 'source': provenance},
                  'displacement_m': round(distance(previous['lat'], previous['lon'], lat, lon), 2)}
        if station['location_source'] == provenance and result['displacement_m'] < .01:
            return {**result, 'status': 'unchanged'}
        if not apply:
            return {**result, 'status': 'preview'}
        now = datetime.now(timezone.utc)
        run_id = conn.execute(EnrichmentRun.__table__.insert().values(started_at=now, finished_at=now, status='success',
            source_url=f'https://api.openstreetmap.org/api/0.6/{object_id}/full.json',
            source_sha256=hashlib.sha256(raw).hexdigest(), source_count=1, excluded_count=0,
            station_count=1, applied_count=1, decisions={'manual_location_correction': 1}).returning(EnrichmentRun.id)).scalar_one()
        conn.execute(EnrichmentMatch.__table__.insert().values(run_id=run_id, station_id=station_id,
            osm_object_id=object_id, latitude=lat, longitude=lon, confidence=1., distance_m=result['displacement_m'],
            decision='manual_location_correction', signals=['operator_review', 'exact_government_reference',
                'fuel_canopy_centroid', reason.strip(), 'previous_location=' + json.dumps(previous, sort_keys=True)]))
        conn.execute(update(Station).where(Station.id == station_id).values(latitude=lat, longitude=lon,
            location_source=provenance, location_confidence=1., updated_at=now))
        return {**result, 'status': 'applied', 'run_id': run_id}
