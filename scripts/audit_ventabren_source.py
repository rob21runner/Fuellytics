"""Audit one station against official current and archived XML snapshots."""
import io
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import time
import xml.etree.ElementTree as ET
import zipfile

import requests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--nearby', action='store_true')
    args = parser.parse_args()
    if args.nearby:
        response = requests.get('https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/prix-des-carburants-en-france-flux-instantane-v2/records',
                                params=dict(where="cp='13122'", select='id,adresse,geom,gazole_prix,e10_prix,sp98_prix', limit=100), timeout=(10, 30))
        response.raise_for_status()
        report = dict(checked_at=datetime.now(timezone.utc).isoformat(), **response.json())
        (Path(__file__).resolve().parents[1] / 'benchmarks/ventabren-nearby-source.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(report))
        return
    checks = []
    with requests.Session() as session:
        for path in ['instantane', 'instantane_ruptures', 'jour/20261023', 'jour/20261024', 'jour/20261025', 'jour/20261026']:
            response = session.get('https://donnees.roulez-eco.fr/opendata/' + path, timeout=(10, 30))
            response.raise_for_status()
            if not zipfile.is_zipfile(io.BytesIO(response.content)):
                checks.append(dict(source=path, status=response.status_code,
                                   content_type=response.headers.get('Content-Type'),
                                   error='Official endpoint did not return a ZIP archive'))
                continue
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                name = next(n for n in archive.namelist() if n.lower().endswith('.xml'))
                root = ET.fromstring(archive.read(name))
            stations = [p for p in root.findall('pdv') if p.get('id') == '13122001']
            checks.append(dict(source=path, server_date=response.headers.get('Date'),
                               station_present=bool(stations),
                               prices=[p.attrib for s in stations for p in s.findall('prix')],
                               closures=[p.attrib for s in stations for p in s.findall('fermeture')],
                               ruptures=[p.attrib for s in stations for p in s.findall('rupture')]))
            time.sleep(.3)
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(), station_id=13122001, checks=checks)
    (Path(__file__).resolve().parents[1] / 'benchmarks/ventabren-source-audit.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))


if __name__ == '__main__':
    main()
