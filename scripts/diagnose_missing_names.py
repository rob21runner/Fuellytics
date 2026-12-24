"""Read-only coverage diagnosis; no external requests or station updates."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collections import Counter, defaultdict
import json
from sqlalchemy import select
from db import engine
from models import Station
from enrich_stations import load_candidates, distance, SpatialIndex

candidates, excluded = load_candidates(Path('.private/osm-fuel.csv.bz2').read_bytes())
refs = defaultdict(list)
for candidate in candidates:
    for identity in candidate.refs:
        refs[identity].append(candidate)
index = SpatialIndex(candidates)
counts = Counter()
examples = []
with engine.connect() as conn:
    stations = conn.execute(select(Station.__table__)).all()
for station in stations:
    if station.brand_name:
        counts['named'] += 1
        continue
    counts['missing'] += 1
    exact = refs.get(station.id, [])
    labelled = [c for c in exact if c.brand]
    if len(labelled) == 1 and len(exact) == 1:
        c = labelled[0]
        meters = distance(station.official_latitude, station.official_longitude, c.lat, c.lon)
        bucket = next((str(r) for r in (100,120,250,500,1000,2000,5000,10000) if meters <= r), 'over_10000')
        counts['unique_reference_distance_' + bucket] += 1
        counts['unique_reference_with_name'] += 1
        if station.cp and c.postcode == station.cp:
            counts['unique_reference_matching_postcode'] += 1
        if len(examples) < 12:
            examples.append(dict(id=station.id, name=c.brand, distance_m=round(meters,1),
                same_postcode=station.cp == c.postcode, osm_object=c.object_id))
    elif exact:
        counts['multiple_reference_objects' if len(exact)>1 else 'reference_has_no_label'] += 1
    else:
        counts['no_reference_in_source'] += 1
result = {'counts': dict(counts), 'examples': examples}
Path('.private/missing-names-diagnosis.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result, indent=2))
