"""Preview/apply a reviewed OSM canopy correction; never an automatic import."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from station_location import correct_location

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', required=True, type=Path, help='Saved OSM /way/<id>/full.json response')
parser.add_argument('--station-id', required=True, type=int)
parser.add_argument('--osm-object', required=True)
parser.add_argument('--reason', required=True)
parser.add_argument('--apply', action='store_true', help='Write correction and audit; default is preview')
args = parser.parse_args()
print(json.dumps(correct_location(args.source, args.station_id, args.osm_object, args.reason, apply=args.apply)))
