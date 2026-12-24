import copy
import csv
import io
import json
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest
from sqlalchemy import select, update, func, event
from sqlalchemy.orm import Session
from benchmarks.baseline import fixture
import fetch_data
from enrich_stations import load_candidates, build_plan, enrich, apply_plan, make_candidate, distance
from models import Station, Prix, Rupture, StationFuelCurrent, EnrichmentRun, EnrichmentMatch
from tests.test_data_path import database


def station(identity=1):
    return SimpleNamespace(id=identity, official_latitude=48.85, official_longitude=2.35, cp="75001", adresse="Rue Victor Hugo")


def osm(identity=101, ref="1", lat=48.8502, lon=2.35, **tags):
    return make_candidate("node", identity, lat, lon, {"amenity": "fuel", "ref:FR:prix-carburants": ref, "brand": "Test Brand", **tags})


def extract(tmp_path, objects=None):
    elements = objects or [dict(type="node", id=101, lat=48.8502, lon=2.35,
        tags={"amenity": "fuel", "ref:FR:prix-carburants": "1", "brand": "Test Brand"})]
    path = tmp_path / "osm.json"
    path.write_text(json.dumps({"elements": elements}))
    return path


def test_exact_reference_and_nearby_match():
    row = build_plan([station()], [osm()])[0]
    assert row["decision"] == "matched" and row["confidence"] == .99
    assert row["osm_object_id"] == "node/101" and row["distance_m"] < 30
    assert "government_reference" in row["signals"]


@pytest.mark.parametrize("candidate", [osm(ref="2"), osm(lat=48.88), osm(ref="")])
def test_wrong_reference_distant_and_nearest_only_never_apply(candidate):
    assert build_plan([station()], [candidate])[0]["decision"] != "matched"


def test_address_evidence_and_ambiguous_candidates():
    candidate = osm(ref="", **{"addr:postcode": "75001", "addr:street": "Rue Victor Hugo"})
    assert build_plan([station()], [candidate])[0]["decision"] == "matched"
    assert build_plan([station()], [osm(), osm(identity=102)])[0]["decision"] == "ambiguous"
    shared = osm(ref="1;2")
    assert all(r["decision"] == "ambiguous_shared_object" for r in build_plan([station(), station(2)], [shared]))


def test_unique_reference_can_recover_name_but_not_authorize_map_correction():
    row = build_plan([station()], [osm(lat=48.855)])[0]
    assert row["decision"] == "matched_brand_only" and row["confidence"] == .98
    assert "name_only_no_position_change" in row["signals"]
    assert row["distance_m"] > 100


@pytest.mark.parametrize("candidates", [
    [osm(lat=48.855, **{"addr:postcode": "69001"})],
    [osm(lat=48.88)],
    [osm(lat=48.855, ref="1;2")],
    [osm(lat=48.855), osm(identity=102, lat=48.855)],
])
def test_reference_name_rejects_conflicts_and_ambiguous_or_distant_objects(candidates):
    assert build_plan([station()], candidates)[0]["decision"] != "matched_brand_only"


def test_reference_name_only_never_changes_coordinates_or_location_confidence(database, tmp_path):
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    path = extract(tmp_path, [dict(type="node", id=101, lat=48.855, lon=2.35,
        tags={"amenity": "fuel", "ref:FR:prix-carburants": "1", "brand": "Reference Brand"})])
    result, plan = enrich(path, bind=database, apply=True)
    assert result["decisions"] == {"applied_brand_only": 1}
    with Session(database) as db:
        row = db.get(Station, 1)
        assert row.brand_name == "Reference Brand" and row.brand_confidence == .98
        assert row.latitude == row.official_latitude == 48.85
        assert row.longitude == row.official_longitude == 2.35
        assert row.location_source == "government" and row.location_confidence is None
        assert db.scalar(select(EnrichmentMatch.decision)) == "applied_brand_only"
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    with Session(database) as db:
        assert db.get(Station, 1).brand_name == "Reference Brand"


def test_reference_name_plan_cannot_overwrite_a_name_added_after_preview(database):
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    with database.connect() as conn:
        originals = conn.execute(select(Station.__table__)).all()
        plan = build_plan(originals, [osm(lat=48.855)])
        conn.commit()
    with database.begin() as conn:
        conn.execute(update(Station).values(brand_name="Already reviewed", brand_source="osm:node/999", brand_confidence=.9))
        assert apply_plan(conn, originals, plan) == 0
    with Session(database) as db:
        assert db.get(Station, 1).brand_name == "Already reviewed"


def test_government_fallback_in_merged_csv_is_not_osm_evidence():
    stream = io.StringIO()
    fields = ["osmose", "osm_id", "osm_type", "lat", "lon", "amenity", "brand", "ref:FR:prix-carburants"]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerow(dict(osmose="opendata", osm_id="", osm_type="", lat=48.85, lon=2.35, amenity="fuel", brand="", **{"ref:FR:prix-carburants": "1"}))
    writer.writerow(dict(osmose="osm+opendata", osm_id="101", osm_type="N", lat=48.85, lon=2.35, amenity="fuel", brand="Test Brand", **{"ref:FR:prix-carburants": "1"}))
    candidates, excluded = load_candidates(stream.getvalue().encode())
    assert len(candidates) == 1 and excluded == 1


def test_inactive_or_nonfuel_source_rejected(tmp_path):
    with pytest.raises(ValueError):
        make_candidate("node", 1, 48.85, 2.35, {"amenity": "fuel", "disused": "yes"})
    with pytest.raises(ValueError):
        make_candidate("node", 1, 48.85, 2.35, {"amenity": "cafe"})


def test_preview_is_read_only_then_apply_is_audited(database, tmp_path):
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    path = extract(tmp_path)
    preview, plan = enrich(path, bind=database)
    assert preview["status"] == "preview" and preview["decisions"] == {"matched": 1}
    with Session(database) as db:
        assert db.get(Station, 1).brand_name is None
        assert db.scalar(select(func.count()).select_from(EnrichmentRun)) == 0
        price_count = db.scalar(select(func.count()).select_from(Prix))
        rupture_count = db.scalar(select(func.count()).select_from(Rupture))
    result, plan = enrich(path, bind=database, apply=True)
    assert result["applied_count"] == 1
    with Session(database) as db:
        row = db.get(Station, 1)
        assert row.official_latitude == 48.85 and row.latitude == 48.8502
        assert row.brand_name == "Test Brand" and row.brand_source == "osm:node/101"
        assert row.location_source == "osm" and row.location_confidence == .99
        assert db.scalar(select(EnrichmentRun.status)) == "success"
        assert db.scalar(select(EnrichmentMatch.decision)) == "applied"
        assert db.scalar(select(func.count()).select_from(Prix)) == price_count
        assert db.scalar(select(func.count()).select_from(Rupture)) == rupture_count
    from tests.test_station_api import client_for, PARAMS
    client = client_for(database)
    marker = client.get("/stations", params=PARAMS).json()[0]
    assert marker["brand"] == "Test Brand" and marker["lat"] == 48.8502
    assert client.get("/stations/1").json()["brand_source"] == "osm:node/101"
    assert client.get("/stations/1/history").json()["station"]["brand"] == "Test Brand"
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    with Session(database) as db:
        assert db.get(Station, 1).latitude == 48.8502


@pytest.mark.parametrize("source,confidence", [("manual", None), ("osm", 1.)])
def test_manual_and_better_matches_protected(database, tmp_path, source, confidence):
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    with database.begin() as conn:
        conn.execute(update(Station).values(latitude=48.8505, location_source=source, location_confidence=confidence,
            brand_name="Existing", brand_source=source, brand_confidence=confidence))
    result, plan = enrich(extract(tmp_path), bind=database, apply=True)
    assert result["decisions"] == {"protected_or_changed": 1}
    with Session(database) as db:
        assert db.get(Station, 1).brand_name == "Existing" and db.get(Station, 1).latitude == 48.8505


def test_changed_official_coordinates_invalidate_stale_plan(database):
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    with database.connect() as conn:
        originals = conn.execute(select(Station.__table__)).all()
        plan = build_plan(originals, [osm()])
        conn.commit()
    with database.begin() as conn:
        conn.execute(update(Station).values(official_latitude=49.))
        assert apply_plan(conn, originals, plan) == 0
    assert plan[0]["decision"] == "protected_or_changed"


def test_duplicate_objects_never_choose_an_arbitrary_brand(tmp_path):
    obj = dict(type="node", id=101, lat=48.8502, lon=2.35, tags={"amenity": "fuel", "brand": "First"})
    duplicate = {**obj, "tags": {"amenity": "fuel", "brand": "Second"}}
    other = {**obj, "id": 102}
    candidates, excluded = load_candidates(extract(tmp_path, [obj, duplicate, other]).read_bytes())
    assert [c.object_id for c in candidates] == ["node/102"] and excluded == 2


def test_bad_source_download_preserves_previous_extract(tmp_path):
    from enrich_stations import download
    target = tmp_path / "source.csv.bz2"
    target.write_bytes(b"previous extract")
    response = SimpleNamespace(content=b"not a valid OSM export", raise_for_status=lambda: None)
    with patch("enrich_stations.requests.get", return_value=response), pytest.raises(ValueError):
        download(target)
    assert target.read_bytes() == b"previous extract"
    assert len(list(tmp_path.iterdir())) == 1


def test_enrichment_failure_rolls_back_and_audits(database, tmp_path):
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    from enrich_stations import apply_plan as original
    def fail(conn, stations, plan):
        original(conn, stations, plan)
        raise RuntimeError("simulated failure")
    with patch("enrich_stations.apply_plan", fail), pytest.raises(RuntimeError):
        enrich(extract(tmp_path), bind=database, apply=True)
    with Session(database) as db:
        assert db.get(Station, 1).brand_name is None
        assert db.scalar(select(EnrichmentRun.status)) == "failed"
        assert db.scalar(select(func.count()).select_from(EnrichmentMatch)) == 0


def test_import_preserves_enrichment_committed_after_its_preload(database):
    if database.dialect.name != "postgresql":
        pytest.skip("Requires independent PostgreSQL writers")
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    staged, release = Event(), Event()
    original = fetch_data.upsert
    def wait_before_write(conn, table, rows, keys, **kwargs):
        if table.name == "stations":
            staged.set()
            if not release.wait(20):
                raise TimeoutError("Enrichment did not release importer")
        return original(conn, table, rows, keys, **kwargs)
    with ThreadPoolExecutor(max_workers=1) as pool, patch.object(fetch_data, "upsert", wait_before_write):
        worker = pool.submit(fetch_data.fetch_and_store, source=fixture(1), bind=database)
        try:
            assert staged.wait(15)
            with database.begin() as conn:
                conn.execute(update(Station).values(latitude=48.8502, location_source="osm", location_confidence=.99))
        finally:
            release.set()
        assert worker.result(timeout=15)["status"] == "success"
    with Session(database) as db:
        assert db.get(Station, 1).latitude == 48.8502
        assert db.get(Station, 1).official_latitude == 48.85


def test_price_and_enrichment_jobs_serialize_writes_without_blocking_reads(database, tmp_path):
    if database.dialect.name != "postgresql":
        pytest.skip("Requires independent PostgreSQL writers")
    from tests.test_station_api import client_for, PARAMS
    fetch_data.fetch_and_store(source=fixture(1), bind=database)
    staged, price_arrived, release = Event(), Event(), Event()
    original_enrich, original_price = apply_plan, fetch_data.apply_snapshot
    def hold_enrichment(conn, stations, plan):
        result = original_enrich(conn, stations, plan)
        staged.set()
        if not release.wait(20):
            raise TimeoutError("Test did not release enrichment transaction")
        return result
    def price_phase(conn, normalized, now):
        price_arrived.set()
        return original_price(conn, normalized, now)
    with ThreadPoolExecutor(max_workers=2) as pool, patch("enrich_stations.apply_plan", hold_enrichment), \
         patch.object(fetch_data, "apply_snapshot", price_phase):
        enrichment = pool.submit(enrich, extract(tmp_path), bind=database, apply=True)
        try:
            assert staged.wait(15)
            prices = pool.submit(fetch_data.fetch_and_store, source=fixture(1), bind=database)
            assert price_arrived.wait(10)
            marker = client_for(database).get("/stations", params=PARAMS).json()[0]
            assert marker["brand"] is None and marker["lat"] == 48.85
            assert not prices.done()
        finally:
            release.set()
        assert enrichment.result(timeout=15)[0]["status"] == "success"
        assert prices.result(timeout=15)["status"] == "success"
    with Session(database) as db:
        assert db.get(Station, 1).latitude == 48.8502
        assert db.get(Station, 1).brand_name == "Test Brand"
