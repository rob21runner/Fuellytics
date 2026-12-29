"""Verify the reporting flow using isolated SQLite, not the live RobCore queue."""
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


def isolated_engine():
    from db import engine

    directory = Path(os.environ["FUELLYTICS_QA_DIR"]).resolve()
    assert directory.is_relative_to((ROOT / ".private").resolve())
    assert engine.url.drivername == "sqlite"
    assert Path(engine.url.database).resolve() == directory / "qa.db"
    return engine


def seed():
    from benchmarks.baseline import fixture
    from fetch_data import fetch_and_store
    from datetime import datetime, timezone

    engine = isolated_engine()
    sample = fixture(1)
    sample["features"][0]["properties"]["sp95_maj"] = datetime.now(timezone.utc).isoformat()
    fetch_and_store(source=sample, bind=engine)
    engine.dispose()


def dispatch_test_notification():
    from unittest.mock import patch
    from sqlalchemy import func, select
    from models import PushDevice, PushThreshold
    from push_alerts import PushSession, dispatch

    assert os.environ.get("FUELLYTICS_QA_REAL_PUSH") == "1"
    engine = isolated_engine()
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(PushDevice)) == 1
        assert connection.execute(select(PushThreshold.station_id, PushThreshold.fuel_type,
                                         PushThreshold.threshold)).all() == [(1, "SP95", 1800)]
    original_request = PushSession.request

    def trace_request(session, method, url, **kwargs):
        try:
            response = original_request(session, method, url, **kwargs)
        except Exception as error:
            print("Push transport error:", type(error).__name__)
            raise
        print("Push gateway HTTP status:", response.status_code)
        return response

    with patch.object(PushSession, "request", trace_request):
        result = dispatch(engine)
    engine.dispose()
    print(result)
    return 0 if result.get("sent") == 1 else 2


def run(analytics=False, push=False, real_push=False, restart_push=False, polish=False):
    directory = (ROOT / ".private").resolve()
    with tempfile.TemporaryDirectory(prefix="station-report-qa-", dir=directory) as tmp:
        work = Path(tmp).resolve()
        assert work.is_relative_to(directory)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env.update(
            DATABASE_URL="sqlite:///" + str(work / "qa.db"), ENVIRONMENT="development",
            PUBLIC_BASE_URL=origin, ADMIN_USERS="qa-moderator", ADMIN_PASSWORDS="local-report-qa",
            ADS_ENABLED="true" if analytics else "false",
            AD_TITLE="Annonce de test", AD_URL="https://sponsor.example",
            ADMIN_WEBHOOK_URL="", INFO_WEBHOOK_URL="", ERRORS_WEBHOOK_URL="",
            WEB_PUSH_ENABLED="true" if push else "false",
            FUELLYTICS_QA_DIR=str(work), FUELLYTICS_QA_PYTHON=sys.executable,
            FUELLYTICS_QA_REAL_PUSH="1" if real_push else "0",
            FUELLYTICS_QA_RESTART_PUSH="1" if restart_push else "0",
        )
        if push:
            from base64 import urlsafe_b64encode
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
            private = generate_private_key(SECP256R1())
            pem = work / "qa-vapid.pem"
            pem.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
            public = private.public_key().public_bytes(serialization.Encoding.X962,
                                                       serialization.PublicFormat.UncompressedPoint)
            env.update(WEB_PUSH_KEY_FILE=str(pem), WEB_PUSH_SUBJECT="mailto:qa@example.test",
                       QA_PUSH_KEY=urlsafe_b64encode(public).decode().rstrip("="))
            if real_push:
                env["WEB_PUSH_SUBJECT"] = "https://fuellytics.robcorp.net/about"
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
        subprocess.run([sys.executable, __file__, "--seed"], cwd=ROOT, env=env, check=True)
        with subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                               "--port", str(port), "--lifespan", "off", "--log-level", "error"],
                              cwd=ROOT, env=env) as server:
            try:
                with httpx.Client(timeout=1, trust_env=False) as client:
                    for _ in range(75):
                        try:
                            if client.get(origin + "/health").is_success:
                                break
                        except httpx.HTTPError:
                            pass
                        if server.poll() is not None:
                            raise RuntimeError("The test server stopped.")
                        time.sleep(.1)
                    else:
                        raise RuntimeError("The test server did not start.")
                script = ("verify_real_web_push.cjs" if real_push else
                          "verify_price_notifications_ui.cjs" if push else
                          "verify_product_metrics_ui.cjs" if analytics else "verify_polish_ui.cjs" if polish else "verify_station_reports_ui.cjs")
                return subprocess.run(["node", f"scripts/{script}", origin], cwd=ROOT, env=env).returncode
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    if "--seed" in sys.argv:
        seed()
    elif "--dispatch-test-notification" in sys.argv:
        raise SystemExit(dispatch_test_notification())
    else:
        restart_push = "--real-push-restart" in sys.argv
        real_push = "--real-push" in sys.argv or restart_push
        raise SystemExit(run(analytics="--analytics" in sys.argv, push="--push" in sys.argv or real_push,
                             real_push=real_push, restart_push=restart_push, polish='--polish' in sys.argv))
