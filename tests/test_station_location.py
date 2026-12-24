import json

import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from benchmarks.baseline import fixture
from fetch_data import fetch_and_store
from enrich_stations import enrich
from models import Station, EnrichmentRun, EnrichmentMatch
from station_location import correct_location, reviewed_canopy
from tests.test_data_path import database


def canopy(tmp_path, ref='1'):
    points = [(48.8529, 2.3499), (48.8531, 2.3499), (48.8531, 2.3501), (48.8529, 2.3501)]
    data = {'elements': [dict(type='node', id=i, lat=lat, lon=lon) for i, (lat, lon) in enumerate(points, 1)] +
        [dict(type='way', id=99, nodes=[1, 2, 3, 4, 1], tags={'amenity': 'fuel', 'building': 'roof', 'ref:FR:prix-carburants': ref})]}
    path = tmp_path/'reviewed.json'
    path.write_text(json.dumps(data))
    return path


def test_reviewed_correction_is_previewed_audited_idempotent_and_preserved(database, tmp_path):
    fetch_and_store(source=fixture(1), bind=database)
    path = canopy(tmp_path)
    preview = correct_location(path, 1, 'way/99', 'User report and canopy verified', bind=database)
    assert preview['status'] == 'preview' and preview['displacement_m'] > 100
    with Session(database) as session:
        assert session.get(Station, 1).location_source == 'government'
        assert session.scalar(select(func.count()).select_from(EnrichmentRun)) == 0
    applied = correct_location(path, 1, 'way/99', 'User report and canopy verified', apply=True, bind=database)
    assert applied['status'] == 'applied'
    assert correct_location(path, 1, 'way/99', 'User report and canopy verified', apply=True, bind=database)['status'] == 'unchanged'
    fetch_and_store(source=fixture(1), bind=database)
    # An ordinary automatic OSM run must not undo an operator-reviewed position.
    automatic = tmp_path/'automatic.json'
    automatic.write_text(json.dumps({'elements': [{'type': 'node', 'id': 101, 'lat': 48.8501, 'lon': 2.35,
        'tags': {'amenity': 'fuel', 'brand': 'Test', 'ref:FR:prix-carburants': '1'}}]}))
    enrich(automatic, apply=True, bind=database)
    with Session(database) as session:
        station = session.get(Station, 1)
        assert station.latitude == pytest.approx(48.853)
        assert station.longitude == pytest.approx(2.35)
        assert station.official_latitude == 48.85
        assert station.location_source == 'manual:osm:way/99'
        match = session.scalar(select(EnrichmentMatch).where(EnrichmentMatch.run_id == applied['run_id']))
        assert match.decision == 'manual_location_correction'
        assert any(signal.startswith('previous_location=') for signal in match.signals)


def test_correction_rejects_wrong_or_shared_government_reference(tmp_path):
    for ref in ['2', '1;2']:
        with pytest.raises(ValueError, match='uniquely match'):
            reviewed_canopy(canopy(tmp_path, ref).read_bytes(), 1, 'way/99')
