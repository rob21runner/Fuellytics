"""Run browser QA against a disposable migrated SQLite instance."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]


def run():
    private = ROOT / ".private"
    private.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="advertising-qa-", dir=private) as temp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env.update(DATABASE_URL="sqlite:///" + str(Path(temp) / "qa.db"), ENVIRONMENT="development",
                   PUBLIC_BASE_URL=origin, APP_SECRET="local-advertising-qa-not-production-secret",
                   PAYMENTS_MODE="test", STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="",
                   ADMIN_USERS="ad-qa", ADMIN_PASSWORDS="local-ad-qa-password",
                   INFO_WEBHOOK_URL="", ERRORS_WEBHOOK_URL="", ADMIN_WEBHOOK_URL="",
                   LIVE_PAYMENTS_ENABLED="false", SMTP_HOST="", MAIL_FROM="",
                   ADS_ENABLED="false", AD_TITLE="", AD_TEXT="", AD_URL="", AD_IMAGE="")
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
        with subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port),
                               "--lifespan", "off", "--log-level", "error"], cwd=ROOT, env=env) as server:
            try:
                with httpx.Client(timeout=1, trust_env=False) as client:
                    for _ in range(100):
                        try:
                            if client.get(origin + "/health").status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        if server.poll() is not None:
                            raise RuntimeError("QA server exited")
                        time.sleep(.1)
                    else:
                        raise RuntimeError("QA server did not start")
                return subprocess.run(["node", "scripts/verify_advertising_admin_ui.cjs", origin], cwd=ROOT, env=env).returncode
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(run())
