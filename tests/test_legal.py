from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
import billing
import legal
from main import app
from models import SupportTicket
from db import get_db
from tests.test_data_path import database

def test_pages_and_public_identity(monkeypatch):
    for key in legal.FIELDS:monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv("PUBLIC_BASE_URL","https://fuel.example")
    monkeypatch.setenv("LEGAL_PUBLISHER","<script>alert(1)</script>")
    client=TestClient(app)
    for route,title in [("/mentions-legales","Mentions légales"),("/confidentialite","Politique de confidentialité"),("/cgu","Conditions générales d’utilisation"),("/cgv","Conditions générales de vente"),("/retractation","Se rétracter en ligne")]:
        result=client.get(route)
        assert result.status_code==200
        assert title in result.text
        assert "noindex" in result.headers["X-Robots-Tag"]
        assert "<script>alert(1)</script>" not in result.text
    assert "&lt;script&gt;" in client.get("/mentions-legales").text
    assert client.get("/privacy",follow_redirects=False).status_code==301
    assert "acceptSalesTerms" in client.get("/account").text

def test_withdrawal_is_idempotent_and_does_not_refund(monkeypatch,database):
    monkeypatch.setenv("PUBLIC_BASE_URL","http://testserver")
    monkeypatch.setenv("PAYMENTS_MODE","test")
    monkeypatch.setenv("APP_SECRET","only-fake-test-secret-"*3)
    monkeypatch.setenv("SMTP_HOST","smtp.test")
    monkeypatch.setenv("MAIL_FROM","support@example.test")
    mail=[]
    def failed(message):raise OSError()
    monkeypatch.setattr(billing,"send_service_mail",failed)
    def session():
        with Session(database) as db:yield db
    app.dependency_overrides[get_db]=session
    try:
        client=TestClient(app)
        key=str(uuid4())
        payload={"name":"Test Client","email":"fake@example.test","reference":None,"purchase_date":"2027-01-01"}
        headers={"Origin":"http://testserver","Idempotency-Key":key}
        r=client.post("/account/withdrawal",json=payload,headers={**headers,"Origin":"https://evil.example"})
        assert r.status_code==403
        r=client.post("/account/withdrawal",json=payload,headers=headers)
        assert r.status_code==201 and not r.json()["email_sent"]
        monkeypatch.setattr(billing,"send_service_mail",mail.append)
        again=client.post("/account/withdrawal",json=payload,headers=headers)
        assert again.status_code==201 and again.json()["email_sent"]
        assert again.json()["ticket_reference"]==key
        assert again.json()["received_at"]==r.json()["received_at"]
        assert key in mail[0].get_content()
        assert str(mail[0]["To"])=="fake@example.test"
        with Session(database) as db:
            tickets=db.scalars(select(SupportTicket)).all()
            assert len(tickets)==1 and tickets[0].status=="withdrawal_pending"
            assert tickets[0].code_hash is None and tickets[0].purchase_id is None
        bad=client.post("/account/withdrawal",json={**payload,"email":"other@example.test"},headers=headers)
        assert bad.status_code==409
    finally:
        app.dependency_overrides.pop(get_db,None)

def test_contract_receipt_keeps_exact_snapshot_and_retries(monkeypatch,database):
    from models import Purchase, UserAccount
    from fastapi import HTTPException
    import pytest
    monkeypatch.setenv("MAIL_FROM","support@example.test")
    uid=str(uuid4())
    ref=str(uuid4())
    with Session(database) as db:
        db.add(UserAccount(id=uid,email="fake@example.test",created_at=billing.now()));db.flush()
        db.add(Purchase(id=ref,request_key=str(uuid4()),browser_hash="test",user_id=uid,status="paid",livemode=True,created_at=billing.now(),paid_at=billing.now(),stripe_session_id="cs_live_test",payment_id="pi_test",single_device=True,legal_terms_version="2027-01-01",legal_terms_html="<html>Exact accepted terms</html>"));db.commit()
    def failed(message):raise OSError()
    monkeypatch.setattr(billing,"send_service_mail",failed)
    with pytest.raises(HTTPException):billing.deliver_contract(database,ref,"cs_live_test","pi_test")
    with Session(database) as db:
        order=db.get(Purchase,ref);assert order.status=="paid" and order.legal_receipt_sent_at is None
    mail=[];monkeypatch.setattr(billing,"send_service_mail",mail.append)
    billing.deliver_contract(database,ref,"cs_live_test","wrong");assert not mail
    billing.deliver_contract(database,ref,"cs_live_test","pi_test")
    billing.deliver_contract(database,ref,"cs_live_test","pi_test")
    assert len(mail)==1
    assert b"Exact accepted terms" in next(mail[0].iter_attachments()).get_payload(decode=True)

def test_live_checkout_signed_receipt_snapshot(monkeypatch,database):
    from types import SimpleNamespace
    from models import Purchase
    from tests.test_monetization import event_for,deliver
    monkeypatch.setenv("PUBLIC_BASE_URL","https://testserver")
    monkeypatch.setenv("PAYMENTS_MODE","live")
    monkeypatch.setenv("LIVE_PAYMENTS_ENABLED","true")
    monkeypatch.setenv("APP_SECRET","only-fake-test-secret-"*3)
    monkeypatch.setenv("STRIPE_SECRET_KEY","sk_live_fixture")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET","whsec_fixture")
    monkeypatch.setenv("SMTP_HOST","smtp.test")
    monkeypatch.setenv("MAIL_FROM","support@example.test")
    for key in legal.FIELDS:monkeypatch.setenv(key,"Verified fake data")
    monkeypatch.setenv("LEGAL_MEDIATOR_URL","https://example.test/mediation")
    monkeypatch.setenv("LEGAL_CONTACT_EMAIL","contact@example.test")
    monkeypatch.setenv("LEGAL_REVIEWED_VERSION",legal.VERSION)
    mail=[];monkeypatch.setattr(billing,"send_service_mail",mail.append)
    calls=[]
    def stripe(url,**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:dict(id="cs_live_test",url="https://checkout.stripe.com/c/pay/cs_live_test",livemode=True))
    monkeypatch.setattr(billing.requests,"post",stripe)
    def session():
        with Session(database) as db:yield db
    app.dependency_overrides[get_db]=session
    try:
        client=TestClient(app,base_url="https://testserver",headers={"Origin":"https://testserver"})
        headers={"Idempotency-Key":str(uuid4())}
        assert client.post("/billing/checkout",headers=headers).status_code==422
        r=client.post("/billing/checkout",headers={**headers,"X-Legal-Terms-Version":legal.VERSION})
        assert r.status_code==200,r.text
        assert calls[0]["data"]["metadata[legal_terms_version]"]==legal.VERSION
        with Session(database) as db:
            order=db.scalar(select(Purchase))
            assert order.legal_terms_version==legal.VERSION
            assert "Verified fake data" in order.legal_terms_html
        event=event_for(order)
        event["livemode"]=True
        event["data"]["object"]["metadata"]["legal_terms_version"]=legal.VERSION
        # A later operator configuration change must not alter the accepted contract.
        monkeypatch.setenv("LEGAL_PUBLISHER","Changed after checkout")
        assert deliver(client,event).status_code==200
        assert deliver(client,event).status_code==200
        assert len(mail)==1
        snapshot=next(mail[0].iter_attachments()).get_payload(decode=True)
        assert b"Verified fake data" in snapshot and b"Changed after checkout" not in snapshot
    finally:
        app.dependency_overrides.pop(get_db,None)
