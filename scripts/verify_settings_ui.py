"""Launch isolated SQLite with synthetic test purchase; no external payment or email."""
import os
from pathlib import Path
import socket
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def seed():
    from db import engine
    from models import UserAccount, Entitlement, Purchase, Device
    import billing
    from sqlalchemy.orm import Session
    path = Path(engine.url.database).resolve()
    assert path.is_relative_to(ROOT / ".private") and path.name == "settings.db"
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        for i in range(1,4):
            uid = f"11111111-1111-4111-8111-11111111111{i}"
            pid = f"22222222-2222-4222-8222-22222222222{i}"
            db.add(UserAccount(id=uid,email=f"local-only-{i}@example.test",created_at=now))
            db.flush()
            db.add(Purchase(id=pid,request_key=str(uuid4()),browser_hash="qa",user_id=uid,status="paid",livemode=False,single_device=True,created_at=now,paid_at=now,activation_consumed_at=now))
            db.flush()
            db.add(Device(id=str(uuid4()),user_id=uid,purchase_id=pid,token_hash=billing.digest("qa-device-token-123456789012345678901234567890-"+str(i)),label="QA",email_verified=False,livemode=False,first_seen_at=now,last_seen_at=now))
        db.commit()



def run():
    with tempfile.TemporaryDirectory(prefix="settings-qa-",dir=ROOT / ".private") as work:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        origin=f"http://127.0.0.1:{port}"
        env={**os.environ,"DATABASE_URL":"sqlite:///"+str(Path(work)/"settings.db"),"ENVIRONMENT":"development",
             "PUBLIC_BASE_URL":origin,"ADMIN_USERS":"qa-admin","ADMIN_PASSWORDS":"only-local-test",
             "APP_SECRET":"local-fixture-never-production-"*2,"PAYMENTS_MODE":"test","STRIPE_SECRET_KEY":"sk_test_fixture",
             "STRIPE_WEBHOOK_SECRET":"whsec_fixture","SMTP_HOST":"","MAIL_FROM":"","ADS_ENABLED":"false",
             "ADMIN_WEBHOOK_URL":"","INFO_WEBHOOK_URL":"","ERRORS_WEBHOOK_URL":""}
        subprocess.run([sys.executable,"-m","alembic","upgrade","head"],cwd=ROOT,env=env,check=True)
        subprocess.run([sys.executable,__file__,"--seed"],cwd=ROOT,env=env,check=True)
        with subprocess.Popen([sys.executable,"-m","uvicorn","main:app","--host","127.0.0.1","--port",str(port),"--lifespan","off","--log-level","error"],cwd=ROOT,env=env,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0) as server:
            try:
                for _ in range(80):
                    try:
                        if httpx.get(origin+"/health",timeout=1,trust_env=False).is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(.15)
                else:raise RuntimeError("QA service not available")
                return subprocess.run(["node","scripts/verify_settings_ui.cjs",origin],cwd=ROOT,env=env).returncode
            finally:
                # Signal the isolated Windows QA process group, including the venv launcher child.
                if os.name=="nt":
                    server.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    server.terminate()
                server.wait(timeout=10)


if __name__=="__main__":
    if "--seed" in sys.argv:seed()
    else:raise SystemExit(run())
