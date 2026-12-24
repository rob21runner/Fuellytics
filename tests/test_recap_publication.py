import json
from unittest.mock import patch
import pytest
from routes.recap import publish_recap
from tests.test_data_path import database


def test_old_recap_remains_readable_until_atomic_publication(tmp_path):
    path = tmp_path / "SP95.json"
    path.write_text(json.dumps({"date": ["2025-05-07"]}))
    import os
    replace = os.replace
    def check_before_replace(source, destination):
        assert json.loads(path.read_text())["date"] == ["2025-05-07"]
        with open(source, encoding="utf-8") as stream:
            assert json.load(stream)["date"] == ["2026-10-25"]
        replace(source, destination)
    with patch("routes.recap.os.replace", check_before_replace):
        publish_recap(str(path), {"date": ["2026-10-25"]})
    assert json.loads(path.read_text())["date"] == ["2026-10-25"]
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("skip", [False, True])
def test_import_cli_rebuilds_recap_by_default(database, tmp_path, monkeypatch, skip):
    import runpy
    import sys
    import db
    from benchmarks.baseline import fixture
    source = tmp_path / "source.json"
    source.write_text(json.dumps(fixture(1)))
    monkeypatch.setattr(db, "engine", database)
    monkeypatch.setattr(sys, "argv", ["fetch_data.py", "--source", str(source)] + (["--skip-recap"] if skip else []))
    with patch("routes.recap.calculate_zones") as recap:
        runpy.run_path("fetch_data.py", run_name="__main__")
        assert recap.call_count == (0 if skip else 1)


def test_failed_recap_write_keeps_previous_file(tmp_path):
    path = tmp_path / "SP95.json"
    path.write_text('{"status":"previous"}')
    with patch("routes.recap.json.dump", side_effect=OSError("simulated failure")):
        with pytest.raises(OSError):
            publish_recap(str(path), {"status": "new"})
    assert json.loads(path.read_text()) == {"status": "previous"}
    assert len(list(tmp_path.iterdir())) == 1
