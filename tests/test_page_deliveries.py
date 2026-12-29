from datetime import datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from audience_models import PageDelivery
from models import Interaction
from product_metrics import PARIS
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, report_client


def test_public_deliveries_are_separate_from_consent(database, monkeypatch):
    client=report_client(database, monkeypatch)
    monkeypatch.setenv("PAGE_DELIVERY_COUNTS","true")
    today=datetime.now(PARIS).date().isoformat()
    query="?from="+today+"&to="+today
    assert client.get("/api/admin/page-deliveries"+query).status_code==401
    page=client.get("/")
    assert page.status_code==200 and "audience-choice.js" in page.text
    assert client.get("/overview").status_code==200
    assert client.get("/about").status_code==200
    assert client.get("/prix-carburant").status_code==200
    assert client.get("/not-present").status_code==404
    assert client.get("/account").status_code==200
    assert client.get("/overview").status_code==200
    payload={"userId":str(uuid4()),"page":"/","type":"pageview","data":{}}
    assert client.post("/track/",json=payload).status_code==204
    with Session(database) as db:
        assert db.query(Interaction).count()==0
        assert {r.page:r.count for r in db.scalars(select(PageDelivery))}=={"map":1,"overview":2,"about":1,"city":1}
    response=client.get("/api/admin/page-deliveries"+query,auth=ADMIN,headers={"Referer":"http://testserver/admin"})
    assert response.status_code==200
    stats=response.json()
    assert stats["total"]==5 and stats["pages"]["overview"]==2
    assert stats["available_since"]==today and stats["daily"]==[{"day":today,"count":5}]
    assert response.headers["cache-control"]=="private, no-store"
    assert client.post("/privacy/preferences",headers={"Origin":"http://testserver"},json={"analytics":True}).status_code==200
    assert client.post("/track/",json=payload).status_code==200
    with Session(database) as db:
        assert db.query(Interaction).count()==1
        assert set(PageDelivery.__table__.columns.keys())=={"day","page","count"}


def test_disabled_and_invalid_routes_do_not_count(database,monkeypatch):
    client=report_client(database,monkeypatch)
    monkeypatch.setenv("PAGE_DELIVERY_COUNTS","false")
    assert client.get("/").status_code==200
    assert client.get("/prix-carburant/ville-inexistante/e10").status_code==404
    with Session(database) as db:
        assert db.query(PageDelivery).count()==0
