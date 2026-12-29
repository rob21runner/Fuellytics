"""Real browser checks with disposable migrated SQLite only."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]
def run():
    with tempfile.TemporaryDirectory(prefix="audience-qa-",dir=ROOT/".private") as work:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
        origin=f"http://127.0.0.1:{port}"
        env={**os.environ,"DATABASE_URL":"sqlite:///"+str(Path(work)/"audience.db"),"ENVIRONMENT":"development",
             "PAGE_DELIVERY_COUNTS":"true","PUBLIC_BASE_URL":origin,"ADMIN_USERS":"qa-admin","ADMIN_PASSWORDS":"only-local-test",
             "APP_SECRET":"local-fixture-never-production-"*2,"PAYMENTS_MODE":"test","STRIPE_SECRET_KEY":"","STRIPE_WEBHOOK_SECRET":"",
             "SMTP_HOST":"","MAIL_FROM":"","ADS_ENABLED":"false","ADMIN_WEBHOOK_URL":"","INFO_WEBHOOK_URL":"","ERRORS_WEBHOOK_URL":""}
        subprocess.run([sys.executable,"-m","alembic","upgrade","head"],cwd=ROOT,env=env,check=True)
        with subprocess.Popen([sys.executable,"-m","uvicorn","main:app","--host","127.0.0.1","--port",str(port),"--lifespan","off","--log-level","error"],cwd=ROOT,env=env) as server:
            try:
                for _ in range(80):
                    try:
                        if httpx.get(origin+"/health",timeout=1,trust_env=False).is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.15)
                else:raise RuntimeError("QA service not available")
                return subprocess.run(["node","scripts/verify_audience_ui.cjs",origin],cwd=ROOT,env=env).returncode
            finally:
                server.terminate()
                server.wait(timeout=10)
if __name__=="__main__":raise SystemExit(run())
