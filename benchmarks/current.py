"""Replay a fixture on the configured DB and capture timings/SQL counts."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import event
from benchmarks.baseline import fixture
from db import engine
from fetch_data import fetch_and_store, download


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--stations", type=int, default=1000)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/current.json"))
    args = parser.parse_args()
    download_ms = None
    if args.download:
        tick = perf_counter()
        raw = download()
        download_ms = round((perf_counter() - tick) * 1000)
        args.source = args.source or Path("benchmarks/national.geojson")
        args.source.write_bytes(raw)
        Path("benchmarks/download.json").write_text(json.dumps({"download_ms": download_ms, "bytes": len(raw)}, indent=2))
    data = json.loads(args.source.read_bytes()) if args.source else fixture(args.stations)
    counts = {"sql": 0, "select": 0}
    def listener(conn, cursor, statement, parameters, context, many):
        counts["sql"] += 1
        counts["select"] += statement.lstrip().upper().startswith("SELECT")
    event.listen(engine, "before_cursor_execute", listener)
    tick = perf_counter()
    result = fetch_and_store(source=data)
    elapsed = perf_counter() - tick
    result = {"seconds": round(elapsed, 4), **counts, "download_ms_measured": download_ms,
              "dialect": engine.dialect.name, "recap": "excluded", **result}
    args.output.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(json.dumps(result, indent=2, default=str))
