"""Manual network ads: no ads from a missing/disabled configuration."""
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from advertising_models import AdSenseSettings
from tests.test_data_path import database
from tests.test_station_seo import seed_stations, site_client
from tests.test_station_reports import ADMIN
from tests.test_monetization import paid_user
from monetization import DEVICE_COOKIE
from routes import admin
import billing
import pytest

DOMAIN = "https://fuellytics.robcorp.net"
ORIGIN = {"Origin": DOMAIN}
SETTINGS = dict(publisher="ca-pub-0000000000000000", station_slot="12345",
                city_slot="67890", enabled=True, approved=True, cmp_ready=True, manual_only=True)
PATH = "/api/admin/adsense"


@pytest.fixture
def site(database, monkeypatch):
    paths = seed_stations(database)
    client = site_client(database, monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", DOMAIN)
    monkeypatch.setenv("PUBLIC_INDEXING_ENABLED", "true")
    monkeypatch.setenv("ADSENSE_ENABLED", "true")
    monkeypatch.setenv("PAYMENTS_MODE", "test")
    monkeypatch.setattr(admin, "admin_users", [ADMIN[0]])
    monkeypatch.setattr(admin, "admin_passwords", [ADMIN[1]])
    monkeypatch.setattr(admin, "attempts_by_ip", admin.defaultdict(list))
    monkeypatch.setattr(admin, "recent_success_by_ip", {})
    monkeypatch.setattr(admin.logger, "log_admin_attempt", lambda *args: None)
    return client, paths


def save(client, **changes):
    return client.put(PATH, json={**SETTINGS, **changes}, auth=ADMIN, headers=ORIGIN)


def test_admin_is_closed_by_default(site, database):
    client, paths = site
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, auth=ADMIN).json()["settings"]["enabled"] is False
    assert "data-network-ad" not in client.get(paths[1]).text
    assert client.put(PATH, auth=ADMIN, json=SETTINGS, headers={"Origin":"https://evil.example"}).status_code == 403
    for changes in ({"cmp_ready":False}, {"approved":False}, {"manual_only":False},
                    {"publisher":"<script>"}, {"station_slot":"012x"}, {"city_slot":"12345"},
                    {"station_slot":"","city_slot":""}):
        assert save(client, **changes).status_code == 422
    assert save(client, enabled=False, approved=False, cmp_ready=False, manual_only=False).status_code == 200
    assert client.get("/ads/adsense/station").json()["configuration"] is None
    assert save(client).json()["ready"] is True


def test_manual_public_placements_only(site, monkeypatch):
    client, paths = site
    assert save(client).status_code == 200
    for url, placement in ((paths[1], "station"), ("/prix-carburant/aix-en-provence/e10", "city")):
        response = client.get(url)
        assert response.status_code == 200
        assert 'data-network-ad="'+placement+'"' in response.text
        assert "pagead2.googlesyndication.com" not in response.text
        assert "ca-pub-" not in response.text and "<ins" not in response.text
        assert "private, no-store" in response.headers["cache-control"]
        assert "Cookie" in response.headers["vary"]
        assert response.headers["Referrer-Policy"]=="strict-origin-when-cross-origin"
    for url in ("/", "/overview", "/about", "/account", "/prix-carburant",
                paths[3], paths[6], "/station-service/999999999", "/prix-carburant/unknown/e10"):
        assert "data-network-ad" not in client.get(url).text
    cfg=client.get("/ads/adsense/station")
    assert cfg.json()["configuration"] == {"publisher":SETTINGS["publisher"], "slot":"12345"}
    assert "no-store" in cfg.headers["cache-control"]
    assert client.get("/ads/adsense/city", headers={"Sec-GPC":"1"}).json()["configuration"] is None
    assert "data-network-ad" not in client.get(paths[1],headers={"DNT":"1"}).text
    monkeypatch.setenv("ADSENSE_ENABLED","false")
    assert "data-network-ad" not in client.get(paths[1]).text
    monkeypatch.setenv("ADSENSE_ENABLED","true")
    monkeypatch.setenv("PUBLIC_BASE_URL","https://fuellytics-v2.robcorp.net")
    assert "data-network-ad" not in client.get(paths[1]).text


def test_no_network_for_entitled_or_missing_db(site, database):
    client, paths = site
    assert save(client).status_code == 200
    uid=paid_user(database)
    with Session(database) as db:
        secret,_=billing.activate_device(db,uid,"QA",email_verified=True);db.commit()
    client.cookies.set(DEVICE_COOKIE,secret)
    assert "data-network-ad" not in client.get(paths[1]).text
    assert "adsense.js" not in client.get(paths[1]).text
    assert client.get("/ads/adsense/station").json()["configuration"] is None
    client.cookies.delete(DEVICE_COOKIE)
    AdSenseSettings.__table__.drop(database)
    assert client.get(paths[1]).status_code == 200
    assert "data-network-ad" not in client.get(paths[1]).text
    assert client.get(PATH,auth=ADMIN).status_code==503


def test_old_public_host_redirects_without_webhook_redirect(site, monkeypatch):
    client, paths = site
    monkeypatch.setenv("PUBLIC_LEGACY_HOSTS","fuellytics-v2.robcorp.net")
    old="https://fuellytics-v2.robcorp.net"
    for url in ("/?fuel=e10", paths[1], "/station/1/e10", "/sitemap.xml", "/sitemap-pages.xml", "/sitemap-villes.xml", "/sitemap-stations.xml", "/robots.txt"):
        result=client.get(old+url)
        assert result.status_code==308 and result.headers["location"]==DOMAIN+url
    assert client.post(old+"/billing/webhook",content=b"{}").status_code != 308
    assert client.get(DOMAIN+paths[1]).status_code==200
    assert client.get("https://fake.example"+paths[1]).status_code==200

def test_complimentary_profile_is_optional_admin_grant_is_not_payment(site,database,monkeypatch):
    from models import ComplimentaryProfile,Purchase
    from monetization import PROFILE_COOKIE
    from sqlalchemy import select,func
    from uuid import uuid4
    client,paths=site
    monkeypatch.setenv('APP_SECRET','only-fake-test-secret-'*3)
    assert save(client).status_code==200
    assert client.get('/monetization/status').json()['profile_reference'] is None
    with Session(database) as db:assert db.scalar(select(func.count()).select_from(ComplimentaryProfile))==0
    assert client.post('/account/profile',headers={'Origin':'https://evil.example'}).status_code==403
    r=client.post('/account/profile',headers=ORIGIN)
    assert r.status_code==200,r.text
    ref=r.json()['reference'];token=r.cookies.get(PROFILE_COOKIE)
    assert token and token!=ref and 'HttpOnly' in r.headers['set-cookie'] and 'Secure' in r.headers['set-cookie']
    assert token not in r.text
    own={'Cookie':PROFILE_COOKIE+'='+token}
    assert client.get('/monetization/status',headers=own).json()['profile_reference']==ref
    assert not client.get('/monetization/status',headers=own).json()['ad_free']
    endpoint='/api/admin/setup/profile/'+ref
    assert client.get(endpoint).status_code==401
    assert client.get(endpoint,auth=ADMIN).status_code==200
    body={'enabled':True,'confirmed':True}
    assert client.post(endpoint+'/gift',auth=ADMIN,headers={'Origin':'https://evil.example'},json=body).status_code==403
    assert client.post(endpoint+'/gift',auth=ADMIN,headers=ORIGIN,json={'enabled':True,'confirmed':False}).status_code==422
    assert client.post(endpoint+'/gift',auth=ADMIN,headers=ORIGIN,json=body).json()['active']
    assert client.get('/monetization/status',headers=own).json()['gift_ad_free']
    assert client.get('/ads/banner',headers=own).status_code==204
    assert client.get('/ads/adsense/station',headers=own).json()['configuration'] is None
    assert 'data-network-ad' not in client.get(paths[1],headers=own).text
    assert 'data-network-ad' not in client.get('/prix-carburant/aix-en-provence/e10',headers=own).text
    fake={'Cookie':PROFILE_COOKIE+'='+ref}
    assert not client.get('/monetization/status',headers=fake).json()['ad_free']
    assert client.get('/ads/adsense/station',headers=fake).json()['configuration'] is not None
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Purchase))==0
        row=db.get(ComplimentaryProfile,ref)
        assert row.token_hash==billing.digest(token) and row.token_hash!=token
    monkeypatch.setenv('PAYMENTS_MODE','live')
    assert client.get('/monetization/status',headers=own).json()['gift_ad_free']
    assert not client.post(endpoint+'/gift',auth=ADMIN,headers=ORIGIN,json={'enabled':False,'confirmed':True}).json()['active']
    assert not client.get('/monetization/status',headers=own).json()['ad_free']
    assert client.get('/ads/adsense/station',headers=own).json()['configuration'] is not None
