"""Read-only IGN probe using public Paris coordinates, never a user's GPS."""
import json
import argparse
from datetime import datetime, timezone
from pathlib import Path
import time

import requests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe-advertised-paths', action='store_true')
    args = parser.parse_args()
    base = 'https://data.geopf.fr/navigation'
    checks = []
    with requests.Session() as session:
        session.headers['Accept'] = 'application/json'
        response = session.get(base + '/getcapabilities', timeout=(5, 15))
        response.raise_for_status()
        resources = [r['id'] for r in response.json().get('resources', [])
                     if any(o['id'] == 'route' for o in r.get('availableOperations', []))]
        checks.append(dict(path='/getcapabilities', status=response.status_code,
                           route_resources=resources))
        resource = next((r for r in ('bdtopo-osrm', 'bdtopo-valhalla') if r in resources), None)
        paths = ['/itineraire']
        if args.probe_advertised_paths:
            paths.extend(['/route', '/route/', '/itineraire/route'])
        for path in paths if resource else []:
            time.sleep(.4)
            response = session.get(base + path, params={
                'resource': resource, 'start': '2.337306,48.849319',
                'end': '2.367776,48.852891', 'profile': 'car',
                'distanceUnit': 'meter', 'timeUnit': 'second',
            }, timeout=(5, 15))
            try:
                body = response.json()
            except ValueError:
                body = None
            checks.append(dict(path=path, resource=resource,
                               status=response.status_code,
                               cors=response.headers.get('Access-Control-Allow-Origin'),
                               error=body.get('error') if isinstance(body, dict) else None,
                               distance=body.get('distance') if isinstance(body, dict) else None))
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(),
                  synthetic_public_coordinates=True, checks=checks)
    output = Path(__file__).resolve().parents[1] / 'benchmarks/ign-availability.json'
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report))
    return 0 if resource and checks[-1]['status'] == 200 and checks[-1]['distance'] is not None else 1


if __name__ == '__main__':
    raise SystemExit(main())
