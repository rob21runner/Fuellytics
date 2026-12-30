"""Isolated disposable database and real routes for frontend acceptance tests."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx
ROOT = Path(__file__).resolve().parents[1]
private = ROOT / ".private"
private.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="ui-quality-",dir=private) as work:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    origin=f"http://127.0.0.1:{port}"
    env={**os.environ,"DATABASE_URL":"sqlite:///"+str(Path(work)/"qa.db"),"ENVIRONMENT":"development",
         "PUBLIC_BASE_URL":origin,"APP_SECRET":"local-ui-test-never-production-"*2,"PAYMENTS_MODE":"test",
         "STRIPE_SECRET_KEY":"","STRIPE_WEBHOOK_SECRET":"","SMTP_HOST":"","MAIL_FROM":"","ADS_ENABLED":"false",
         "PAGE_DELIVERY_COUNTS":"false","ADMIN_WEBHOOK_URL":"","INFO_WEBHOOK_URL":"","ERRORS_WEBHOOK_URL":""}
    subprocess.run([sys.executable,"-m","alembic","upgrade","head"],cwd=ROOT,env=env,check=True)
    with subprocess.Popen([sys.executable,"-m","uvicorn","main:app","--host","127.0.0.1","--port",str(port),"--lifespan","off","--log-level","error"],cwd=ROOT,env=env) as server:
        try:
            for _ in range(80):
                try:
                    if httpx.get(origin+"/health",timeout=1,trust_env=False).is_success:break
                except httpx.HTTPError:pass
                time.sleep(.15)
            else:raise RuntimeError("QA service not available")
            script=sys.argv[1] if len(sys.argv)>1 else "scripts/verify_ui_quality_dec30.cjs"
            raise SystemExit(subprocess.run(["node",script,origin],cwd=ROOT,env=env).returncode)
        finally:
            server.terminate()
            server.wait(timeout=10)
