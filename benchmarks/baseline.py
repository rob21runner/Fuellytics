"""Run the unmodified legacy importer in an isolated temporary SQLite DB."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
import types
# Freeze legacy model mappings independently of the new application metadata.
from sqlalchemy.orm import declarative_base
legacy_db = types.ModuleType("db")
legacy_db.Base = declarative_base()
legacy_db.SessionLocal = None
spec = importlib.util.spec_from_file_location("legacy_models", Path(__file__).with_name("legacy_models.py"))
models = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"db": legacy_db}):
    spec.loader.exec_module(models)


def fixture(count):
    return {"type": "FeatureCollection", "features": [
        {"geometry": {"type": "Point", "coordinates": [2.35, 48.85]},
         "properties": {"id": i + 1, "cp": "75001", "ville": "Paris",
                        "adresse": "Test", "departement": "Paris", "region": "Ile-de-France",
                        **{f"{fuel}_{key}": value for fuel in ("gazole", "sp95", "e85", "gplc", "e10", "sp98")
                           for key, value in (("prix", 1.799), ("maj", "2026-10-24T10:00:00+00:00"))},
                        "e10_rupture_debut": "2026-10-24T11:00:00+00:00", "e10_rupture_type": "temporaire"}}
        for i in range(count)]}


def run(data):
    spec = importlib.util.spec_from_file_location("legacy_importer", Path(__file__).with_name("legacy_importer.py"))
    legacy = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"models": models}):
        spec.loader.exec_module(legacy)
    with tempfile.TemporaryDirectory() as tmp:
        engine = create_engine("sqlite:///" + str(Path(tmp) / "baseline.db"))
        models.Base.metadata.create_all(engine)
        counts = {"sql": 0, "select": 0}
        def count_sql(conn, cursor, statement, params, context, many):
            counts["sql"] += 1
            counts["select"] += statement.lstrip().upper().startswith("SELECT")
        event.listen(engine, "before_cursor_execute", count_sql)
        failures = []
        with patch.object(legacy, "SessionLocal", sessionmaker(engine)), \
             patch.object(legacy.requests, "get", return_value=SimpleNamespace(json=lambda: data)), \
             patch.object(legacy, "calculate_zones"), \
             patch.object(legacy.logger, "log_info_start", return_value=SimpleNamespace(update=lambda *a: None)), \
             patch.object(legacy.logger, "log_error", side_effect=lambda exc, **kw: failures.append(str(exc))):
            start = time.perf_counter()
            legacy.fetch_and_store()
            elapsed = time.perf_counter() - start
        result = {"seconds": round(elapsed, 4), **counts, "download": "excluded (fixture replay)",
                  "recap": "excluded", "errors": failures}
        with engine.connect() as conn:
            result["rows"] = {table: conn.scalar(select(func.count()).select_from(models.Base.metadata.tables[table]))
                              for table in ("stations", "prix", "ruptures")}
        engine.dispose()
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stations", type=int, default=1000)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/baseline.json"))
    args = parser.parse_args()
    data = json.loads(args.source.read_text()) if args.source else fixture(args.stations)
    result = run(data)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
