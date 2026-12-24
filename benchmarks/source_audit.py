"""Summarize source anomalies without exporting addresses or personal data."""
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fetch_data import FUELS

data = json.loads(Path('benchmarks/national.geojson').read_bytes())
counts = Counter()
types = Counter()
ids = set()
for feature in data['features']:
    p = feature['properties']
    counts['duplicate_station_ids'] += p['id'] in ids
    ids.add(p['id'])
    coordinates = feature.get('geometry', {}).get('coordinates')
    counts['zero_coordinate_pairs'] += coordinates == [0, 0]
    for fuel in FUELS:
        f = fuel.lower()
        price, maj = p.get(f + '_prix'), p.get(f + '_maj')
        kind = p.get(f + '_rupture_type')
        if kind:
            types[kind] += 1
        counts['price_timestamp_mismatch'] += (price is None) != (maj is None)
        counts['price_present_during_rupture'] += price is not None and kind is not None
        counts['missing_price_and_rupture'] += price is None and kind is None
        offered = {str(v).upper() for v in p.get('carburants_disponibles') or []}
        counts['listed_available_without_price'] += fuel in offered and price is None
result = {'station_count': len(ids), 'rupture_types': dict(types), 'checks': dict(counts)}
Path('benchmarks/source-audit.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
