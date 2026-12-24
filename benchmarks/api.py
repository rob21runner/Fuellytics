"""Real HTTP benchmark, optionally while an independent national importer runs.

Uses DATABASE_URL and no application lifecycle webhooks. Import stays a separate
process, as in production. Does not modify the saved national source snapshot.
"""
import argparse
from collections import Counter
import importlib.util
import json
import math
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
from time import perf_counter, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
import uvicorn
from fastapi import FastAPI
from sqlalchemy import event, select, text, case, or_
from starlette.middleware.gzip import GZipMiddleware
from db import engine
from models import Station
from health import database_health

VIEWPORTS = [dict(x_min=2.20, y_min=48.78, x_max=2.45, y_max=48.94, fuel="SP95"),
             dict(x_min=5.30, y_min=43.45, x_max=5.55, y_max=43.65, fuel="E10"),
             dict(x_min=4.70, y_min=45.65, x_max=4.95, y_max=45.85, fuel="GAZOLE")]


def percentile(values, p):
    return sorted(values)[max(0, math.ceil(len(values) * p) - 1)] if values else None


def summary(values):
    return {"requests": len(values), "p50_ms": round(percentile(values, .5), 2),
            "p95_ms": round(percentile(values, .95), 2), "max_ms": round(max(values), 2)} if values else {}


def run(args):
    if args.legacy:
        spec = importlib.util.spec_from_file_location("legacy_stations", Path(__file__).with_name("legacy_stations.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        router = module.router
    else:
        from routes.stations import router
    app = FastAPI()
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.include_router(router)
    from routes.recap import router as recap_router
    app.include_router(recap_router)
    app.get("/health")(lambda: database_health(engine))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False))
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    worker = None
    started = perf_counter()
    try:
        while not server.started:
            if perf_counter() - started > 10:
                raise RuntimeError("Benchmark HTTP server failed to start")
            sleep(.05)
        with engine.connect() as conn:
            station_id = conn.scalar(select(Station.id).order_by(Station.id).limit(1))
            enrichment_query = select(Station.id,
                case((Station.location_source == 'osm',Station.latitude),else_=None),
                case((Station.location_source == 'osm',Station.longitude),else_=None),
                Station.location_source, Station.location_confidence, Station.brand_name, Station.brand_source, Station.brand_confidence).where(
                    or_(Station.location_source == "osm",Station.brand_source.like('osm:%'))).order_by(Station.id)
            enrichment_before = conn.execute(enrichment_query).all()
        assert station_id is not None
        count = {"select": 0}
        def listener(conn, cursor, statement, params, context, many):
            if statement.lstrip().upper().startswith("SELECT"):
                count["select"] += 1
        event.listen(engine, "before_cursor_execute", listener)
        timings = {"map": [], "detail": [], "health": [], "zones": []}
        query_counts, zone_counts, zone_sizes, errors, data_reads = [], [], [], [], 0
        during = {"map": [], "detail": [], "health": [], "zones": []}
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", follow_redirects=True, timeout=args.timeout, trust_env=False) as client:
            # Warm the connection pool, without introducing a response cache.
            assert client.get("/health").status_code == 200
            def request(kind, path, params=None):
                nonlocal data_reads
                before = count["select"]
                active = worker is not None and worker.poll() is None
                tick = perf_counter()
                try:
                    response = client.get(path, params=params)
                    elapsed = (perf_counter() - tick) * 1000
                    if response.status_code != 200:
                        errors.append(f"{kind}: HTTP {response.status_code}")
                        return
                    body = response.json()
                    if kind == "map":
                        if not isinstance(body, list) or not body:
                            errors.append("Map returned no data in an occupied viewport")
                        data_reads += len(body)
                        query_counts.append(count["select"] - before)
                    if kind == "detail" and not body.get("station", body).get("id"):
                        errors.append("Detail missing station identity")
                    if kind == "zones":
                        zone_counts.append(count['select']-before)
                        zone_sizes.append(len(response.content))
                        if not isinstance(body.get('zones'),list):
                            errors.append('Invalid zone aggregate response')
                    if kind == "health" and body.get("db") != "ok":
                        errors.append("Database health failed")
                    timings[kind].append(elapsed)
                    if active:
                        during[kind].append(elapsed)
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append(f"{kind}: {type(exc).__name__}")
            detail = f"/stations/{station_id}/history" if args.legacy else f"/stations/{station_id}"
            for i in range(args.iterations):
                request("map", "/stations/" if args.legacy else "/stations", VIEWPORTS[i % len(VIEWPORTS)])
                request("detail", detail)
                if not args.legacy:
                    request('zones','/map/zones',dict(zone_type='region' if i%2 else 'departement',fuel=VIEWPORTS[i%3]['fuel']))
            before_import = {k: summary(v) for k, v in timings.items()}
            if args.during_sync:
                # All writes are in the separate worker's transaction. API requests
                # below each use independent pooled DB connections.
                worker_command = [sys.executable, "fetch_data.py", "--skip-recap"]
                if args.source:
                    worker_command.extend(["--source", str(args.source)])
                worker = subprocess.Popen(worker_command,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline, i = perf_counter() + 180, 0
                while worker.poll() is None and perf_counter() < deadline:
                    request("map", "/stations", VIEWPORTS[i % len(VIEWPORTS)])
                    request("detail", detail)
                    request("health", "/health")
                    request('zones','/map/zones',dict(zone_type='region' if i%2 else 'departement',fuel=VIEWPORTS[i%3]['fuel']))
                    i += 1
                    sleep(.05)
                if worker.poll() is None:
                    worker.terminate()
                    errors.append("Import exceeded 180-second benchmark deadline")
                output, stderr = worker.communicate(timeout=15)
                if worker.returncode:
                    errors.append("Importer failed (inspect local worker manually)")
                else:
                    imported = json.loads(output.strip())
                    if imported["status"] != "success":
                        errors.append("Import did not fully succeed")
                # Verify reads also recover immediately after publication.
                request("map", "/stations", VIEWPORTS[0])
                request("detail", detail)
                request("health", "/health")
        event.remove(engine, "before_cursor_execute", listener)
        if args.during_sync:
            with engine.connect() as conn:
                enrichment_after = conn.execute(enrichment_query).all()
            if enrichment_before != enrichment_after:
                errors.append("Import modified previously enriched display coordinates or brand data")
        if not args.legacy:
            from routes.stations import map_query
            compiled = map_query(**VIEWPORTS[0]).compile(engine, compile_kwargs={"literal_binds": True})
            with engine.connect() as conn:
                plan = conn.scalar(text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + str(compiled)))
            Path("benchmarks/map-query-plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        result = {"implementation": "legacy" if args.legacy else "current", "transport": "HTTP loopback + SSH to RobCore PostgreSQL",
                  "uncached": True, "timings": {k: summary(v) for k, v in timings.items()},
                  "http_timeout_seconds": args.timeout,
                  "source": str(args.source) if args.source else "live_official_feed",
                  "before_import": before_import,
                  "during_import": {k: summary(v) for k, v in during.items()},
                  "map_selects_per_request": dict(Counter(query_counts)), "station_rows_read": data_reads,
                  "zone_selects_per_request": dict(Counter(zone_counts)), "max_zone_payload_bytes": max(zone_sizes,default=0),
                  "errors": errors}
        if args.during_sync and worker.returncode == 0:
            result["import"] = imported
            result["enrichment_checked_count"] = len(enrichment_before)
            result["enrichment_preserved"] = enrichment_before == enrichment_after
        args.output.write_text(json.dumps(result, indent=2, default=str) + "\n")
        print(json.dumps(result, indent=2, default=str))
        if errors:
            raise SystemExit(1)
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            worker.wait(timeout=15)
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", action="store_true")
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=5)
    parser.add_argument("--during-sync", action="store_true")
    parser.add_argument("--source", type=Path, help="Optional saved snapshot; default downloads fresh official data")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.legacy and args.during_sync:
        parser.error("Concurrent publication check uses the new API")
    run(args)
