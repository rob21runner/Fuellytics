"""Isolated browser QA; no actual Stripe call, e-mail or real customer data."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def seed():
    from sqlalchemy.engine import make_url
    url=make_url(os.environ['DATABASE_URL'])
    assert os.environ.get('FUELLYTICS_MONETIZATION_QA')=='1' and url.drivername=='sqlite'
    assert Path(url.database).resolve().is_relative_to((ROOT/'.private').resolve())
    from db import engine
    from sqlalchemy.orm import Session
    from models import UserAccount, Entitlement, MagicLink
    from fetch_data import fetch_and_store
    from benchmarks.baseline import fixture
    import billing
    import secrets
    from uuid import uuid4
    from datetime import timedelta
    data=fixture(1);props=data['features'][0]['properties'];props.pop('e10_rupture_debut');props.pop('e10_rupture_type')
    fetch_and_store(source=data,bind=engine)
    values={}
    with Session(engine) as db:
        for kind in ['premium','recovery']:
            uid=str(uuid4());db.add(UserAccount(id=uid,email=kind+'@example.com',created_at=billing.now()));db.flush()
            db.add(Entitlement(id=str(uuid4()),user_id=uid,type='ad_free',status='active',livemode=False,provider='stripe',provider_payment_id='pi_'+uid,purchased_at=billing.now()));db.flush()
            for i in range(1 if kind=='premium' else 3):
                raw,_=billing.activate_device(db,uid,'Appareil de test '+str(i+1),email_verified=True)
                if kind=='premium':values['premium']=raw
            if kind=='recovery':
                raw=secrets.token_urlsafe(32);values['magic']=raw
                db.add(MagicLink(id=str(uuid4()),user_id=uid,livemode=False,token_hash=billing.digest(raw),expires_at=billing.now()+timedelta(minutes=15)))
        db.commit()
    engine.dispose();print(json.dumps(values))


def run():
    import httpx
    private=(ROOT/'.private').resolve();private.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='monetization-qa-',dir=private) as temp:
        directory=Path(temp).resolve();assert directory.is_relative_to(private)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        origin=f'http://127.0.0.1:{port}'
        env=os.environ.copy();env.update(DATABASE_URL='sqlite:///'+str(directory/'qa.db'),ENVIRONMENT='development',
            PUBLIC_BASE_URL=origin,APP_SECRET='local-browser-qa-only-not-a-production-secret',PAYMENTS_MODE='test',
            STRIPE_SECRET_KEY='sk_test_browser_fixture',STRIPE_WEBHOOK_SECRET='whsec_browser_fixture',LIVE_PAYMENTS_ENABLED='false',
            SMTP_HOST='',MAIL_FROM='',ADS_ENABLED='true',AD_TITLE='Bannière de test',AD_TEXT='Campagne locale sans suivi.',AD_URL='https://sponsor.example',AD_IMAGE='',FUELLYTICS_MONETIZATION_QA='1')
        subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,check=True,capture_output=True)
        result=subprocess.run([sys.executable,__file__,'--seed'],cwd=ROOT,env=env,check=True,capture_output=True,text=True)
        tokens=json.loads(result.stdout);env.update(QA_PREMIUM_DEVICE=tokens['premium'],QA_MAGIC_LINK=tokens['magic'])
        with subprocess.Popen([sys.executable,'-m','uvicorn','main:app','--host','127.0.0.1','--port',str(port),'--lifespan','off','--log-level','error'],cwd=ROOT,env=env) as server:
            try:
                with httpx.Client(timeout=1,trust_env=False) as client:
                    for _ in range(100):
                        try:
                            if client.get(origin+'/health').status_code==200:break
                        except httpx.HTTPError:pass
                        if server.poll() is not None:raise RuntimeError('QA server exited')
                        time.sleep(.1)
                    else:raise RuntimeError('QA server did not start')
                completed=subprocess.run(['node','scripts/verify_monetization_ui.cjs',origin],cwd=ROOT,env=env)
                return completed.returncode
            finally:server.terminate();server.wait(timeout=10)


if __name__=='__main__':
    if '--seed' in sys.argv:seed()
    else:raise SystemExit(run())
