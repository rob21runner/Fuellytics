"""Chromium/real HTTP station SEO checks with a disposable migrated fixture."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def seed():
    from datetime import datetime, timezone, timedelta
    from db import engine
    from models import Station, StationFuelCurrent
    from sqlalchemy.orm import Session
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add(Station(id=13122001, brand_name="TotalEnergies", ville="Aix-en-Provence", cp="13100",
            adresse="28 avenue de la Provence", latitude=43.53, longitude=5.43,
            departement="Bouches-du-Rhône", automate_24_24=True))
        db.add(StationFuelCurrent(station_id=13122001, fuel_type="E10", price=1.599,
            is_sold=True, is_available=True, price_updated_at=now, source_seen_at=now))
        db.add(StationFuelCurrent(station_id=13122001, fuel_type="GAZOLE", price=1.499,
            is_sold=True, is_available=False, price_updated_at=now, source_seen_at=now,
            rupture_type="temporaire", rupture_started_at=now))
        db.add(StationFuelCurrent(station_id=13122001, fuel_type="SP98", price=1.899,
            is_sold=True, is_available=True, price_updated_at=now-timedelta(days=8), source_seen_at=now))
        db.commit()

def run():
    private = ROOT / ".private"
    private.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="station-seo-qa-", dir=private) as work:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        env = {**os.environ, "DATABASE_URL": "sqlite:///" + str(Path(work) / "station.db"),
               "ENVIRONMENT": "development", "PUBLIC_INDEXING_ENABLED":"true",
               "PUBLIC_BASE_URL":origin, "PAGE_DELIVERY_COUNTS":"true",
               "DAILY_BROWSER_COUNTS":"true","APP_SECRET":"local-fixture-never-production-"*2,
               "PAYMENTS_MODE":"test","STRIPE_SECRET_KEY":"","STRIPE_WEBHOOK_SECRET":"",
               "SMTP_HOST":"","MAIL_FROM":"","ADS_ENABLED":"false","ADMIN_WEBHOOK_URL":"",
               "INFO_WEBHOOK_URL":"","ERRORS_WEBHOOK_URL":""}
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
        subprocess.run([sys.executable, __file__, "--seed"], cwd=ROOT, env=env, check=True)
        with subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host","127.0.0.1",
                "--port",str(port),"--lifespan","off","--log-level","error"],cwd=ROOT,env=env) as server:
            try:
                for _ in range(100):
                    try:
                        if httpx.get(origin + "/health", timeout=1, trust_env=False).is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.15)
                else:raise RuntimeError("QA service not available")
                return subprocess.run(["node","scripts/verify_station_seo_ui.cjs",origin],cwd=ROOT,env=env).returncode
            finally:
                server.terminate()
                server.wait(timeout=10)

if __name__ == "__main__":
    if "--seed" in sys.argv: seed()
    else: raise SystemExit(run())
