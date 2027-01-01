import hashlib
import hmac
import json
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.orm import Session

import billing
from db import get_db
from models import Purchase, UserAccount, Entitlement, Device, MagicLink, PaymentEvent, Interaction, SupportTicket
from monetization import DEVICE_COOKIE, CONSENT_COOKIE, consent_value
from routes import account, track
from tests.test_data_path import database


@pytest.fixture(autouse=True)
def config(monkeypatch):
    for key in ('SMTP_HOST','MAIL_FROM','ADS_ENABLED','AD_TITLE','AD_TEXT','AD_URL','AD_IMAGE'):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('PUBLIC_BASE_URL','http://testserver')
    monkeypatch.setenv('APP_SECRET','test-only-not-a-production-secret-0123456789')
    monkeypatch.setenv('PAYMENTS_MODE','test')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_fixture')
    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET','whsec_fixture')
    monkeypatch.setenv('LIVE_PAYMENTS_ENABLED','false')


def client_for(database):
    from routes import admin_setup
    app=FastAPI();app.include_router(account.router);app.include_router(track.router);app.include_router(admin_setup.router)
    from main import root
    app.get('/',response_class=HTMLResponse)(root)
    def session():
        with Session(database) as db:yield db
    app.dependency_overrides[get_db]=session
    return TestClient(app,headers={'Origin':'http://testserver'})


def fake_stripe(monkeypatch,calls):
    def post(url,**kwargs):
        assert url=='https://api.stripe.com/v1/checkout/sessions'
        assert kwargs['timeout']==(5,15)
        calls.append(kwargs)
        oid=kwargs['data']['client_reference_id'].replace('-','')
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:dict(id='cs_test_'+oid,url='https://checkout.stripe.com/c/pay/cs_test_'+oid,livemode=False))
    monkeypatch.setattr(billing.requests,'post',post)


def start(client,database,monkeypatch):
    calls=[];fake_stripe(monkeypatch,calls)
    response=client.post('/billing/checkout',headers={'Idempotency-Key':str(uuid4())})
    assert response.status_code==200,response.text
    with Session(database) as db:return db.scalar(select(Purchase).where(Purchase.id==calls[-1]['data']['client_reference_id']))


def event_for(order,**changes):
    obj=dict(id=order.stripe_session_id,client_reference_id=order.id,mode='payment',payment_status='paid',currency='eur',amount_total=200,
        metadata=dict(product='ad_free',fuellytics_order_id=order.id),payment_intent='pi_'+order.id.replace('-',''),customer_details=dict(email='Alice@example.com'))
    obj.update(changes)
    return dict(id='evt_'+uuid4().hex,type='checkout.session.completed',livemode=False,data=dict(object=obj))


def deliver(client,event,timestamp=None,secret=None):
    raw=json.dumps(event,separators=(',',':')).encode();timestamp=int(time.time()) if timestamp is None else timestamp
    signature=hmac.new((secret or os.environ['STRIPE_WEBHOOK_SECRET']).encode(),str(timestamp).encode()+b'.'+raw,hashlib.sha256).hexdigest()
    return client.post('/billing/webhook',content=raw,headers={'Stripe-Signature':f't={timestamp},v1={signature}','Content-Type':'application/json'})


def paid_user(database):
    uid=str(uuid4())
    with Session(database) as db:
        db.add(UserAccount(id=uid,email=uid+'@example.com',created_at=billing.now()));db.flush()
        db.add(Entitlement(id=str(uuid4()),user_id=uid,type='ad_free',status='active',livemode=False,provider='stripe',provider_payment_id='pi_'+uid,purchased_at=billing.now()));db.commit()
    return uid


def magic(database,uid,expired=False):
    raw=secrets.token_urlsafe(32)
    with Session(database) as db:
        db.add(MagicLink(id=str(uuid4()),user_id=uid,livemode=False,token_hash=billing.digest(raw),expires_at=billing.now()+timedelta(minutes=-1 if expired else 15)));db.commit()
    return raw


def test_checkout_uses_fixed_price_origin_and_idempotency(database,monkeypatch):
    client=client_for(database);calls=[];fake_stripe(monkeypatch,calls);key=str(uuid4())
    assert client.post('/billing/checkout',headers={'Idempotency-Key':key,'Origin':'https://evil.example'}).status_code==403
    response=client.post('/billing/checkout',headers={'Idempotency-Key':key},json={'amount':0,'premium':True})
    assert response.status_code==200
    assert calls[-1]['data']['line_items[0][price_data][unit_amount]']=='200'
    assert calls[-1]['data']['line_items[0][price_data][currency]']=='eur'
    assert calls[-1]['data']['adaptive_pricing[enabled]']=='false'
    assert calls[-1]['data']['allowed_payment_method_types[0]']=='card'
    assert 'payment_method_types[0]' not in calls[-1]['data']
    assert calls[-1]['headers']['Stripe-Version']=='2026-09-30.endive'
    assert 'HttpOnly' in response.headers['set-cookie'] and 'SameSite=lax' in response.headers['set-cookie']
    assert client.post('/billing/checkout',headers={'Idempotency-Key':key}).status_code==200
    assert calls[0]['headers']['Idempotency-Key']==calls[1]['headers']['Idempotency-Key']
    assert calls[0]['data']['expires_at']==calls[1]['data']['expires_at']
    assert 1800 <= calls[0]['data']['expires_at']-int(billing.now().timestamp()) <= 2700
    assert 'Max-Age=3600' in response.headers['set-cookie']
    attacker=client_for(database)
    assert attacker.post('/billing/checkout',headers={'Idempotency-Key':key}).status_code==403
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Purchase))==1


def test_stripe_checkout_failure_is_safe_and_retryable(database,monkeypatch,caplog):
    client=client_for(database); key=str(uuid4())
    def reject(*args,**kwargs):
        upstream=billing.requests.Response();upstream.status_code=400
        raise billing.requests.HTTPError('private upstream details',response=upstream)
    monkeypatch.setattr(billing.requests,'post',reject)
    failed=client.post('/billing/checkout',headers={'Idempotency-Key':key})
    assert failed.status_code==502 and failed.headers['content-type'].startswith('application/json')
    assert 'private upstream details' not in failed.text and 'private upstream details' not in caplog.text
    assert 'HTTP 400' in caplog.text
    with Session(database) as db:
        order=db.scalar(select(Purchase).where(Purchase.request_key==key))
        assert order.status=='pending' and order.stripe_session_id is None
    calls=[];fake_stripe(monkeypatch,calls)
    assert client.post('/billing/checkout',headers={'Idempotency-Key':key}).status_code==200
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Purchase))==1


def test_payment_email_normalization_supports_international_domains():
    assert billing.normalize_email(' Alice@Éxample.fr ')=='alice@xn--xample-9ua.fr'
    assert billing.normalize_email('Céline@example.com')=='céline@example.com'
    with pytest.raises(ValueError):billing.normalize_email('a@example.com\r\nBcc:someone@example.com')


def test_loopback_checkout_returns_to_the_same_cookie_host(monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL','http://127.0.0.1:8010')
    calls=[];fake_stripe(monkeypatch,calls)
    billing.stripe_checkout(SimpleNamespace(id=str(uuid4()),created_at=billing.now(),legal_terms_version=None),'http://localhost:8010')
    assert calls[0]['data']['success_url'].startswith('http://localhost:8010/account')
    billing.stripe_checkout(SimpleNamespace(id=str(uuid4()),created_at=billing.now(),legal_terms_version=None),'https://evil.example')
    assert calls[1]['data']['success_url'].startswith('http://127.0.0.1:8010/account')


@pytest.mark.parametrize('change',[dict(amount_total=199),dict(amount_total=201),dict(currency='usd'),dict(mode='subscription'),dict(metadata={})])
def test_bad_amount_or_product_cannot_grant_entitlement(database,monkeypatch,change):
    client=client_for(database);order=start(client,database,monkeypatch)
    assert deliver(client,event_for(order,**change)).status_code==400
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Entitlement))==0
        assert db.scalar(select(func.count()).select_from(PaymentEvent))==0


def test_signature_expiry_and_live_test_isolation(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch);event=event_for(order)
    assert deliver(client,event,secret='wrong-secret').status_code==400
    assert deliver(client,event,timestamp=int(time.time())-301).status_code==400
    event['livemode']=True
    assert deliver(client,event).status_code==400
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==202
    assert client.get('/monetization/status').json()['ad_free'] is False


def test_webhook_is_idempotent_and_redirect_alone_never_grants(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch)
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==202
    event=event_for(order,payment_status='unpaid');assert deliver(client,event).status_code==200
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==202
    event=event_for(order)
    assert deliver(client,event).status_code==200
    assert deliver(client,event).status_code==200
    other=event_for(order);assert deliver(client,other).status_code==200
    outsider=client_for(database)
    assert outsider.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403
    first=client.post('/billing/activate',json={'session_id':order.stripe_session_id})
    assert first.status_code==200 and first.json()['ad_free']
    assert 'HttpOnly' in first.headers['set-cookie']
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200
    state=client.get('/monetization/status').json();assert state['ad_free'] and not state['account']['email_verified']
    token=client.cookies.get(DEVICE_COOKIE)
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Entitlement))==0
        assert db.scalar(select(Device.purchase_id))==order.id
        assert db.scalar(select(func.count()).select_from(Device))==1
        assert db.scalar(select(Device.token_hash))==billing.digest(token)
        assert db.scalar(select(UserAccount.email))=='alice@example.com'
    monkeypatch.setenv('PAYMENTS_MODE','live')
    assert client.get('/monetization/status').json()['ad_free'] is False
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403


def test_magic_one_use_expiry_and_no_session_fixation(database):
    uid=paid_user(database);client=client_for(database)
    assert client.post('/account/activate',json={'token':magic(database,uid,expired=True)}).status_code==400
    token=magic(database,uid)
    client.cookies.set(DEVICE_COOKIE,'attacker-chosen-cookie',domain='testserver.local',path='/')
    result=client.post('/account/activate',json={'token':token});assert result.status_code==200,result.text
    assert client.cookies.get(DEVICE_COOKIE)!='attacker-chosen-cookie'
    assert client.get('/monetization/status').json()['account']['email_verified']
    assert client.post('/account/activate',json={'token':token}).status_code==400
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Device))==1


def test_device_limit_expired_slots_and_replacement(database):
    uid=paid_user(database)
    with Session(database) as db:
        raw,expired=billing.activate_device(db,uid,'Expired');expired.last_seen_at=billing.now()-timedelta(days=366);db.commit()
        for i in range(3):billing.activate_device(db,uid,'Device '+str(i));db.commit()
    client=client_for(database);token=magic(database,uid)
    blocked=client.post('/account/activate',json={'token':token})
    assert blocked.status_code==409
    devices=blocked.json()['detail']['devices'];assert len(devices)==3
    result=client.post('/account/activate',json={'token':token,'replace_device_id':devices[0]['id']})
    assert result.status_code==200,result.text
    with Session(database) as db:
        assert len(billing.active_devices(db,uid))==3
        assert db.get(Device,devices[0]['id']).revoked_at is not None
    own=result.json()['device_id']
    assert client.post('/account/devices/'+own+'/revoke',json={}).status_code==200
    assert client.get('/monetization/status').json()['ad_free'] is False


def test_purchase_cookie_cannot_manage_an_existing_emails_other_devices(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch);assert deliver(client,event_for(order)).status_code==200
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200
    second=client_for(database);other_order=start(second,database,monkeypatch)
    assert deliver(second,event_for(other_order)).status_code==200
    oid=second.post('/billing/activate',json={'session_id':other_order.stripe_session_id}).json()['device_id']
    assert second.get('/monetization/status').json()['ad_free']
    assert client.post('/account/devices/'+oid+'/revoke',json={}).status_code==403
    assert len(client.get('/monetization/status').json()['account']['devices'])==1


def test_refund_is_idempotent_and_refund_before_purchase_stays_refunded(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch);paid=event_for(order)
    refund=dict(id='evt_'+uuid4().hex,type='charge.refunded',livemode=False,data=dict(object=dict(refunded=True,payment_intent=paid['data']['object']['payment_intent'])))
    assert deliver(client,refund).status_code==200
    assert deliver(client,refund).status_code==200
    assert deliver(client,paid).status_code==200
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Entitlement))==0


def test_recovery_email_is_generic_and_only_token_hash_is_stored(database,monkeypatch):
    uid=paid_user(database);sent=[]
    monkeypatch.setenv('SMTP_HOST','smtp.fixture');monkeypatch.setenv('MAIL_FROM','noreply@example.com')
    monkeypatch.setattr(billing,'send_magic',lambda email,token:sent.append((email,token)))
    with Session(database) as db:email=db.get(UserAccount,uid).email
    client=client_for(database)
    known=client.post('/account/recovery',json={'email':email})
    unknown=client.post('/account/recovery',json={'email':'nobody@example.com'})
    assert known.status_code==unknown.status_code==200 and known.json()==unknown.json()
    assert len(sent)==1
    with Session(database) as db:assert db.scalar(select(MagicLink.token_hash))==billing.digest(sent[0][1])


def test_ads_suppressed_server_side_and_consent_defaults_off(database,monkeypatch):
    monkeypatch.setenv('ADS_ENABLED','true');monkeypatch.setenv('AD_TITLE','Sponsor </script><img src=x>')
    monkeypatch.setenv('AD_URL','https://sponsor.example')
    client=client_for(database)
    assert client.get('/ads/banner').status_code==200
    root=client.get('/');assert 'Sponsor </script><img' not in root.text
    assert 'private, no-store'==root.headers['cache-control']
    assert client.post('/track/',json={'type':'search'}).status_code==204
    consent=client.post('/privacy/preferences',json={'analytics':True});assert consent.status_code==200
    assert client.cookies.get(CONSENT_COOKIE)
    uid=paid_user(database)
    with Session(database) as db:raw,_=billing.activate_device(db,uid,'Test');db.commit()
    client.cookies.set(DEVICE_COOKIE,raw)
    assert client.get('/ads/banner').status_code==204
    value=client.get('/monetization/status').json();assert value['ad_free'] and value['campaign'] is None


def test_rate_limits_are_persistent(database,monkeypatch):
    client=client_for(database);calls=[];fake_stripe(monkeypatch,calls)
    for i in range(10):assert client.post('/billing/checkout',headers={'Idempotency-Key':str(uuid4())}).status_code==200
    assert client.post('/billing/checkout',headers={'Idempotency-Key':str(uuid4())}).status_code==429
    assert len(calls)==10


def test_parallel_postgresql_activations_never_exceed_three(database):
    if database.dialect.name!='postgresql':pytest.skip('PostgreSQL row locks required')
    uid=paid_user(database)
    def activate(index):
        with Session(database) as db:
            try:billing.activate_device(db,uid,'Concurrent '+str(index));db.commit();return True
            except HTTPException as exc:db.rollback();assert exc.status_code==409;return False
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(activate,range(4)))
    assert sum(results)==3
    with Session(database) as db:assert len(billing.active_devices(db,uid))==3


def test_parallel_postgresql_magic_link_is_consumed_once(database):
    if database.dialect.name!='postgresql':pytest.skip('PostgreSQL row locks required')
    uid=paid_user(database);token=magic(database,uid)
    def activate(_):
        client=client_for(database)
        return client.post('/account/activate',json={'token':token}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(activate,range(2)))
    assert sorted(statuses)==[200,400]
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Device))==1


def test_refund_revokes_access_without_erasing_another_valid_purchase(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch)
    event=event_for(order);assert deliver(client,event).status_code==200
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200
    second_client=client_for(database);second=start(second_client,database,monkeypatch)
    second_event=event_for(second);assert deliver(second_client,second_event).status_code==200
    assert second_client.post('/billing/activate',json={'session_id':second.stripe_session_id}).status_code==200
    for index,payment in enumerate([event,second_event]):
        refund=dict(id='evt_'+uuid4().hex,type='charge.refunded',livemode=False,data=dict(object=dict(refunded=True,payment_intent=payment['data']['object']['payment_intent'])))
        assert deliver(client,refund).status_code==200
        assert client.get('/monetization/status').json()['ad_free'] is False
        assert second_client.get('/monetization/status').json()['ad_free']==(index==0)


def test_paid_checkout_retry_recovers_activation_without_a_second_charge(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch)
    assert deliver(client,event_for(order)).status_code==200
    def no_second_charge(*args,**kwargs):raise AssertionError('Already paid checkout must not call Stripe')
    monkeypatch.setattr(billing.requests,'post',no_second_charge)
    response=client.post('/billing/checkout',headers={'Idempotency-Key':order.request_key})
    assert response.status_code==200 and response.json()['activation_session_id']==order.stripe_session_id
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200


def test_revoked_purchase_device_cannot_be_resurrected_with_old_checkout(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch)
    assert deliver(client,event_for(order)).status_code==200
    activated=client.post('/billing/activate',json={'session_id':order.stripe_session_id}).json()
    assert client.post('/account/devices/'+activated['device_id']+'/revoke',json={}).status_code==200
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403


def test_consented_analytics_never_store_precise_location(database):
    client=client_for(database)
    assert client.post('/privacy/preferences',json={'analytics':True}).status_code==200
    payload=dict(userId=str(uuid4()),type='stationClick',page='map',data=dict(stationId=123,latitude=43.5,longitude=5.2,search='private address',nested={'lat':43.5}))
    assert client.post('/track/',json=payload).status_code==200
    with Session(database) as db:assert db.scalar(select(Interaction.data))=={'stationId':123}
    assert client.post('/privacy/preferences',json={'analytics':False}).status_code==200
    assert client.post('/track/',json=payload).status_code==204
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Interaction))==1


def test_mail_failure_does_not_reveal_whether_an_address_bought(database,monkeypatch):
    uid=paid_user(database)
    monkeypatch.setenv('SMTP_HOST','smtp.fixture');monkeypatch.setenv('MAIL_FROM','noreply@example.com')
    def unavailable(*args):raise OSError('sensitive-provider-error')
    monkeypatch.setattr(billing,'send_magic',unavailable)
    with Session(database) as db:email=db.get(UserAccount,uid).email
    client=client_for(database)
    a=client.post('/account/recovery',json={'email':email});b=client.post('/account/recovery',json={'email':'unknown@example.com'})
    assert a.status_code==b.status_code==200 and a.json()==b.json()
    with Session(database) as db:assert db.scalar(select(MagicLink.used_at)) is not None


def test_checkout_email_alone_cannot_disclose_other_device_names(database,monkeypatch):
    client=client_for(database);order=start(client,database,monkeypatch)
    assert deliver(client,event_for(order)).status_code==200
    second=client_for(database);second_order=start(second,database,monkeypatch)
    assert deliver(second,event_for(second_order)).status_code==200
    assert second.post('/billing/activate',json={'session_id':second_order.stripe_session_id},headers={'User-Agent':'Firefox/ Linux'}).status_code==200
    response=client.post('/billing/activate',json={'session_id':order.stripe_session_id})
    assert response.status_code==200
    status=client.get('/monetization/status').json()
    assert len(status['account']['devices'])==1 and 'Firefox' not in str(status)
    assert status['account']['support_reference']==order.id
    assert client_for(database).get('/monetization/status').json()['account'] is None


def authorize_admin(client, monkeypatch):
    from routes import admin
    monkeypatch.setattr(admin,'admin_users',['qa-admin'])
    monkeypatch.setattr(admin,'admin_passwords',['qa-password'])
    client.headers.update({'Referer':'http://testserver/admin'})
    return ('qa-admin','qa-password')


def test_single_device_support_transfer_and_replay(database,monkeypatch):
    old=client_for(database);order=start(old,database,monkeypatch)
    assert deliver(old,event_for(order)).status_code==200
    assert old.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200
    new=client_for(database)
    # The reference and email cannot activate or prove ownership.
    assert new.post('/account/transfer',json={'code':order.id}).status_code==422
    ticket=new.post('/account/support',json={'email':'alice@example.com','reference':order.id,'details':'Nouveau téléphone'})
    assert ticket.status_code==201
    tid=ticket.json()['ticket_reference']
    path='/api/admin/setup/tickets/'+tid+'/issue'
    assert new.post(path,json={'purchase_id':order.id,'evidence':'verified_receipt','confirmed':True}).status_code==401
    auth=authorize_admin(new,monkeypatch)
    assert new.get('/api/admin/setup/tickets',auth=auth).json()['tickets'][0]['purchases'][0]['reference']==order.id
    args={'purchase_id':order.id,'evidence':'verified_receipt','confirmed':True}
    assert new.post(path,json=args,auth=auth,headers={'Origin':'https://evil.example'}).status_code==403
    assert new.post(path,json={**args,'confirmed':False},auth=auth).status_code==422
    first=new.post(path,json=args,auth=auth);assert first.status_code==200,first.text
    second=new.post(path,json=args,auth=auth);assert second.status_code==200,second.text
    assert first.json()['code']!=second.json()['code']
    code=second.json()['code']
    assert new.post('/account/transfer',json={'code':first.json()['code']}).status_code==400
    assert old.get('/monetization/status').json()['ad_free'] # still valid before redeem
    with Session(database) as db:assert db.get(SupportTicket,tid).code_hash==billing.digest(code)
    assert new.post('/account/transfer',json={'code':code}).status_code==200
    assert new.get('/monetization/status').json()['ad_free']
    assert not old.get('/monetization/status').json()['ad_free']
    assert old.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403
    assert client_for(database).post('/account/transfer',json={'code':code}).status_code==400
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Device).where(Device.purchase_id==order.id,Device.revoked_at.is_(None)))==1
        assert db.get(SupportTicket,tid).status=='used' and db.get(SupportTicket,tid).code_hash is None


def test_wrong_email_ticket_cannot_issue_and_mode_isolated(database,monkeypatch):
    buyer=client_for(database);order=start(buyer,database,monkeypatch);assert deliver(buyer,event_for(order)).status_code==200
    visitor=client_for(database)
    known=visitor.post('/account/support',json={'email':'alice@example.com','reference':order.id})
    unknown=visitor.post('/account/support',json={'email':'someone@example.com','reference':order.id})
    assert known.status_code==unknown.status_code==201 and known.json()['message']==unknown.json()['message']
    auth=authorize_admin(visitor,monkeypatch)
    args={'purchase_id':order.id,'evidence':'verified_receipt','confirmed':True}
    assert visitor.post('/api/admin/setup/tickets/'+unknown.json()['ticket_reference']+'/issue',auth=auth,json=args).status_code==409
    code=visitor.post('/api/admin/setup/tickets/'+known.json()['ticket_reference']+'/issue',auth=auth,json=args).json()['code']
    monkeypatch.setenv('PAYMENTS_MODE','live')
    assert visitor.post('/account/transfer',json={'code':code}).status_code==400
    monkeypatch.setenv('PAYMENTS_MODE','test')
    assert visitor.post('/account/transfer',json={'code':code}).status_code==200
    assert buyer.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403


def test_legacy_entitlement_retained_independently_of_new_purchase(database,monkeypatch):
    old=client_for(database);order=start(old,database,monkeypatch)
    with Session(database) as db:db.get(Purchase,order.id).single_device=False;db.commit()
    assert deliver(old,event_for(order)).status_code==200
    assert old.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200
    new=client_for(database);single=start(new,database,monkeypatch)
    assert deliver(new,event_for(single)).status_code==200
    assert new.post('/billing/activate',json={'session_id':single.stripe_session_id}).status_code==200
    with Session(database) as db:
        uid=db.scalar(select(UserAccount.id))
        assert len(billing.active_devices(db,uid))==1
        billing.activate_device(db,uid,'Legacy other');db.commit()
    assert old.get('/monetization/status').json()['ad_free']
    assert new.get('/monetization/status').json()['ad_free']


def test_live_checkout_requires_reviewed_legal_details_and_smtp(monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL','https://fuellytics.example')
    monkeypatch.setenv('PAYMENTS_MODE','live')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_live_fixture')
    monkeypatch.setenv('LIVE_PAYMENTS_ENABLED','true')
    from monetization import settings
    assert not settings()['ready']
    import legal
    for key in legal.FIELDS:monkeypatch.setenv(key, 'Test')
    monkeypatch.setenv('LEGAL_MEDIATOR_URL','https://example.test/mediation')
    monkeypatch.setenv('LEGAL_CONTACT_EMAIL','contact@example.test')
    monkeypatch.setenv('LEGAL_REVIEWED_VERSION',legal.VERSION)
    assert not settings()['ready']
    monkeypatch.setenv('SMTP_HOST','smtp.example.test')
    monkeypatch.setenv('MAIL_FROM','contact@example.test')
    assert settings()['ready']


def test_checkout_expired_order_does_not_create_new_session(database,monkeypatch):
    client=client_for(database);calls=[];fake_stripe(monkeypatch,calls)
    key=str(uuid4());assert client.post('/billing/checkout',headers={'Idempotency-Key':key}).status_code==200
    before=billing.now()
    monkeypatch.setattr(billing,'now',lambda:before+timedelta(minutes=46))
    assert client.post('/billing/checkout',headers={'Idempotency-Key':key}).status_code==409
    assert len(calls)==1
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(Purchase))==1


def test_delayed_paid_return_keeps_original_proof(database,monkeypatch):
    client=client_for(database)
    order=start(client,database,monkeypatch)
    first=billing.now()
    monkeypatch.setattr(billing,'now',lambda:first+timedelta(minutes=50))
    assert deliver(client,event_for(order)).status_code==200
    other=client_for(database)
    assert other.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==403
    assert client.post('/billing/activate',json={'session_id':order.stripe_session_id}).status_code==200

def test_email_self_service_selects_one_purchase_and_revokes_only_its_device(database,monkeypatch):
    a=client_for(database); b=client_for(database); new=client_for(database)
    order=start(a,database,monkeypatch); other=start(b,database,monkeypatch)
    for client,purchase in ((a,order),(b,other)):
        assert deliver(client,event_for(purchase)).status_code==200
        assert client.post('/billing/activate',json={'session_id':purchase.stripe_session_id}).status_code==200
    sent=[]
    monkeypatch.setenv('SMTP_HOST','smtp.fixture');monkeypatch.setenv('MAIL_FROM','noreply@example.com')
    monkeypatch.setattr(billing,'send_magic',lambda email,token:sent.append((email,token)))
    assert new.get('/monetization/status').json()['automatic_recovery_ready']
    known=new.post('/account/recovery',json={'email':'ALICE@example.com'})
    unknown=new.post('/account/recovery',json={'email':'unknown@example.com'})
    assert known.status_code==unknown.status_code==200 and known.json()==unknown.json()
    assert len(sent)==1 and sent[0][0]=='alice@example.com'
    token=sent[0][1]
    assert new.post('/account/recovery/options',json={'token':'x'*43}).status_code==400
    assert new.post('/account/recovery/options',json={'token':token},headers={'Origin':'https://evil.example'}).status_code==403
    result=new.post('/account/recovery/options',json={'token':token})
    assert result.status_code==200 and result.headers['cache-control']=='private, no-store'
    assert {p['id'] for p in result.json()['purchases']}=={order.id,other.id}
    assert not result.json()['legacy']
    assert a.get('/monetization/status').json()['ad_free'] and b.get('/monetization/status').json()['ad_free']
    assert new.post('/account/activate',json={'token':token}).status_code==409
    assert new.post('/account/activate',json={'token':token,'purchase_id':str(uuid4())}).status_code==400
    new.cookies.set(DEVICE_COOKIE,'attacker-chosen-cookie',domain='testserver.local',path='/')
    response=new.post('/account/activate',json={'token':token,'purchase_id':order.id})
    assert response.status_code==200,response.text
    assert 'HttpOnly' in response.headers['set-cookie']
    assert new.get('/monetization/status').json()['account']['support_reference']==order.id
    assert not a.get('/monetization/status').json()['ad_free']
    assert b.get('/monetization/status').json()['ad_free']
    assert new.cookies.get(DEVICE_COOKIE)!='attacker-chosen-cookie'
    assert client_for(database).post('/account/activate',json={'token':token,'purchase_id':other.id}).status_code==400
    assert client_for(database).post('/account/recovery/options',json={'token':token}).status_code==400
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Device).where(Device.purchase_id==order.id,Device.revoked_at.is_(None)))==1
        assert db.scalar(select(MagicLink.used_at)) is not None

def test_email_recovery_cannot_transfer_other_customer_or_refunded_purchase(database,monkeypatch):
    a=client_for(database);b=client_for(database);new=client_for(database)
    order=start(a,database,monkeypatch);other=start(b,database,monkeypatch)
    paid=event_for(order);assert deliver(a,paid).status_code==200
    assert deliver(b,event_for(other,customer_details={'email':'bob@example.com'})).status_code==200
    with Session(database) as db:uid=db.get(Purchase,order.id).user_id
    token=magic(database,uid)
    assert new.post('/account/activate',json={'token':token,'purchase_id':other.id}).status_code==400
    refund=dict(id='evt_'+uuid4().hex,type='charge.refunded',livemode=False,data=dict(object=dict(refunded=True,payment_intent=paid['data']['object']['payment_intent'])))
    assert deliver(a,refund).status_code==200
    assert new.post('/account/activate',json={'token':token,'purchase_id':order.id}).status_code==400
    assert not new.get('/monetization/status').json()['ad_free']

def test_automatic_recovery_test_live_isolation_and_expiry(database,monkeypatch):
    a=client_for(database);order=start(a,database,monkeypatch)
    assert deliver(a,event_for(order)).status_code==200
    with Session(database) as db:uid=db.get(Purchase,order.id).user_id
    expired=magic(database,uid,expired=True);token=magic(database,uid)
    assert client_for(database).post('/account/activate',json={'token':expired,'purchase_id':order.id}).status_code==400
    monkeypatch.setenv('PAYMENTS_MODE','live')
    assert client_for(database).post('/account/recovery/options',json={'token':token}).status_code==400
    assert client_for(database).post('/account/activate',json={'token':token,'purchase_id':order.id}).status_code==400

def test_email_recovery_invalidates_other_outstanding_links(database,monkeypatch):
    a=client_for(database);order=start(a,database,monkeypatch)
    assert deliver(a,event_for(order)).status_code==200
    with Session(database) as db:uid=db.get(Purchase,order.id).user_id
    first=magic(database,uid);second=magic(database,uid)
    assert client_for(database).post('/account/activate',json={'token':first,'purchase_id':order.id}).status_code==200
    assert client_for(database).post('/account/activate',json={'token':second,'purchase_id':order.id}).status_code==400

def test_email_recovery_requires_mail_configuration(database):
    client=client_for(database)
    assert not client.get('/monetization/status').json()['automatic_recovery_ready']
    assert client.post('/account/recovery',json={'email':'alice@example.com'}).status_code==503
    assert client.post('/account/support',json={'email':'alice@example.com'}).status_code==201

def test_parallel_email_purchase_recovery_consumes_token_once(database,monkeypatch):
    if database.dialect.name!='postgresql':pytest.skip('PostgreSQL row locks required')
    a=client_for(database);order=start(a,database,monkeypatch)
    assert deliver(a,event_for(order)).status_code==200
    with Session(database) as db:uid=db.get(Purchase,order.id).user_id
    token=magic(database,uid)
    def activate(_):return client_for(database).post('/account/activate',json={'token':token,'purchase_id':order.id}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(activate,range(2)))
    assert sorted(statuses)==[200,400]
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Device).where(Device.purchase_id==order.id,Device.revoked_at.is_(None)))==1

def test_ticket_actions_on_configured_https_alias_only(database,monkeypatch):
    buyer=client_for(database);order=start(buyer,database,monkeypatch)
    assert deliver(buyer,event_for(order)).status_code==200
    visitor=client_for(database)
    ticket=visitor.post('/account/support',json={'email':'alice@example.com','reference':order.id}).json()
    path='/api/admin/setup/tickets/'+ticket['ticket_reference']
    auth=authorize_admin(visitor,monkeypatch)
    monkeypatch.setenv('PUBLIC_BASE_URL','https://fuellytics.example')
    monkeypatch.setenv('PUBLIC_LEGACY_HOSTS','fuellytics-v2.example')
    alias={'Origin':'https://fuellytics-v2.example','Host':'fuellytics-v2.example','Sec-Fetch-Site':'same-origin'}
    args={'purchase_id':order.id,'evidence':'verified_receipt','confirmed':True}
    for bad in ({**alias,'Origin':'null'},{**alias,'Host':'fuellytics.example'},
                {**alias,'Origin':'https://evil.example'},{**alias,'Sec-Fetch-Site':'cross-site'}):
        assert visitor.post(path+'/issue',auth=auth,headers=bad,json=args).status_code==403
        assert visitor.post(path+'/close',auth=auth,headers=bad,json={}).status_code==403
    assert visitor.post(path+'/issue',headers=alias,json=args).status_code==401
    result=visitor.post(path+'/issue',auth=auth,headers=alias,json=args)
    assert result.status_code==200,result.text
    assert visitor.post(path+'/close',auth=auth,headers=alias,json={}).json()=={'closed': True}
    with Session(database) as db:
        item=db.get(SupportTicket,ticket['ticket_reference'])
        assert item.status=='closed' and item.code_hash is None

def test_restricted_stripe_keys_match_test_and_live_only(monkeypatch):
    from monetization import settings, stripe_key_matches_mode
    for prefix in ('sk_test_', 'rk_test_'):
        assert stripe_key_matches_mode(prefix+'fixture',False)
        assert not stripe_key_matches_mode(prefix+'fixture',True)
    for prefix in ('sk_live_','rk_live_'):
        assert stripe_key_matches_mode(prefix+'fixture',True)
        assert not stripe_key_matches_mode(prefix+'fixture',False)
    for invalid in ('pk_test_fixture','sk_org_live_fixture','whsec_fixture','rk_test_',''):
        assert not stripe_key_matches_mode(invalid,False)
        assert not stripe_key_matches_mode(invalid,True)
    monkeypatch.setenv('STRIPE_SECRET_KEY','rk_test_fixture')
    assert settings()['ready']
    monkeypatch.setenv('STRIPE_SECRET_KEY','rk_live_fixture')
    assert not settings()['ready']

def test_offer_hidden_disables_new_checkout_but_allows_existing_activation(database,monkeypatch):
    client=client_for(database)
    order=start(client,database,monkeypatch)
    monkeypatch.setenv('PUBLIC_PURCHASE_OFFER_ENABLED','false')
    state=client.get('/monetization/status').json()
    assert state['purchase_offer_enabled'] is False
    assert state['checkout_ready'] is False
    r=client.post('/billing/checkout',headers={'Idempotency-Key':str(uuid4())})
    assert r.status_code==503
    assert deliver(client,event_for(order)).status_code==200
    res=client.post('/billing/activate',json={'session_id':order.stripe_session_id})
    assert res.status_code==200 and res.json()['ad_free']
    state=client.get('/monetization/status').json()
    assert state['ad_free'] and not state['checkout_ready']
    assert 'id="purchaseCard" class="account-card purchase-card" hidden' in client.get('/account').text
    assert '"purchase_offer_enabled": false' in client.get('/').text
