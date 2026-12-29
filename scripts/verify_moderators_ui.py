"""Run a real local browser against a disposable SQLite database."""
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


def run():
    directory = ROOT / ".private"
    with tempfile.TemporaryDirectory(prefix="moderators-qa-", dir=directory) as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env.update(DATABASE_URL="sqlite:///" + str(Path(tmp) / "qa.db"), ENVIRONMENT="development",
                   PUBLIC_BASE_URL=origin, ADMIN_USERS="qa-admin", ADMIN_PASSWORDS="local-moderator-test-admin",
                   ADMIN_WEBHOOK_URL="", INFO_WEBHOOK_URL="", ERRORS_WEBHOOK_URL="", ADS_ENABLED="false")
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
        with subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port),
                               "--log-level", "warning"], cwd=ROOT, env=env) as server:
            try:
                with httpx.Client(timeout=1, trust_env=False) as client:
                    for _ in range(90):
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
                return subprocess.run(["node", "scripts/verify_moderators_ui.cjs", origin], cwd=ROOT, env=env).returncode
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(run())
