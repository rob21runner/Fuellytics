"""Capture/verify name coverage and unchanged map coordinates after enrichment."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from db import engine
from models import Station, StationFuelCurrent

parser = argparse.ArgumentParser()
parser.add_argument('--before', action='store_true')
args = parser.parse_args()
path = Path('.private/name-coverage-before.json')
with engine.connect() as conn:
    rows = conn.execute(select(Station.id, Station.brand_name, Station.latitude, Station.longitude,
        Station.official_latitude, Station.official_longitude, Station.location_source, Station.location_confidence)).all()
current = {str(r.id): list(r)[1:] for r in rows}
if args.before:
    path.write_text(json.dumps(current), encoding='utf-8')
    print({'stations': len(current), 'named_before': sum(bool(r[0]) for r in current.values())})
else:
    before = json.loads(path.read_text(encoding='utf-8'))
    new = [identity for identity, row in current.items() if row[0] and not before[identity][0]]
    assert all(row[1:] == before[identity][1:] for identity, row in current.items()), 'A position or location source changed'
    summary = {'stations': len(current), 'named_before': sum(bool(r[0]) for r in before.values()),
        'named_after': sum(bool(r[0]) for r in current.values()), 'new_names': len(new),
        'missing_after': sum(not r[0] for r in current.values()), 'all_positions_unchanged': True,
        'named_percent': round(100 * sum(bool(r[0]) for r in current.values()) / len(current), 2)}
    with engine.connect() as conn:
        example = conn.execute(select(Station.id, Station.brand_name).join(StationFuelCurrent).where(
            Station.brand_confidence == .98, StationFuelCurrent.is_available.is_(True)).order_by(Station.id).limit(1)).first()
    if example:
        summary['example_station_id'], summary['example_brand'] = example
    Path('benchmarks/name-coverage.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary))
