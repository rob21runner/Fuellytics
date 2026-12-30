"""Station SEO contracts at the production FastAPI entry point."""
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from db import get_db
from main import app
from models import Station, StationFuelCurrent
from routes import cities
from station_seo import station_path
from tests.test_data_path import database


class Metadata(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.tags = {}
        self.canonical = None
        self.title = ""
        self._title = False
        self.ld = []
        self._json = None
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("name") or attrs.get("property")
            if key:
                self.tags[key] = attrs.get("content")
        elif tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs["href"]
        elif tag == "title":
            self._title = True
        elif tag == "script" and attrs.get("type") == "application/ld+json":
            self._json = ""

    def handle_data(self, data):
        if self._title:
            self.title += data
        elif self._json is not None:
            self._json += data

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        elif tag == "script" and self._json is not None:
            self.ld.append(json.loads(self._json))
            self._json = None


def seed_stations(database):
    now = datetime.now(timezone.utc)
    paths = {}
    with Session(database) as db:
        for index in range(1, 8):
            station = Station(id=index, brand_name="Total Énergies" if index != 3 else None,
                        ville="Aix-en-Provence", cp="13100",
                        departement="Bouches-du-Rhône", region="Provence-Alpes-Côte d'Azur",
                        adresse=f"{index} avenue des <script>pompes</script>", latitude=43.53,
                        longitude=5.43 + index * 0.001, automate_24_24=True)
            if index == 7:
                station.latitude = None
            db.add(station)
            paths[index] = station_path(station)
            seen = now - timedelta(days=2 if index == 5 else 8 if index == 4 else 0)
            updated = now - timedelta(days=10 if index == 5 else 15 if index == 4 else 0)
            if index == 6:
                seen = updated = now + timedelta(hours=1)
            db.add(StationFuelCurrent(station_id=index, fuel_type="E10", price=1.599,
                      is_sold=True,is_available=True,source_seen_at=seen,price_updated_at=updated))
            if index == 1:
                db.add(StationFuelCurrent(station_id=index, fuel_type="GAZOLE", price=1.488,
                      is_sold=True,is_available=False,source_seen_at=now,price_updated_at=now,
                      rupture_type="temporaire",rupture_started_at=now))
                db.add(StationFuelCurrent(station_id=index, fuel_type="SP98", price=1.899,
                      is_sold=True,is_available=True,source_seen_at=now,price_updated_at=now-timedelta(days=8)))
        db.commit()
    return paths


def site_client(database, monkeypatch, enabled=True):
    monkeypatch.setattr(cities,"catalog",cities.CityCatalog())
    monkeypatch.setenv("PUBLIC_BASE_URL","https://fuel.example")
    monkeypatch.setenv("PUBLIC_INDEXING_ENABLED","true" if enabled else "false")
    monkeypatch.setenv("PAGE_DELIVERY_COUNTS","false")
    monkeypatch.setenv("SYNC_STALE_SECONDS","3600")
    monkeypatch.setenv("PRICE_STALE_SECONDS","604800")
    def session():
        with Session(database) as db:
            yield db
    monkeypatch.setitem(app.dependency_overrides,get_db,session)
    return TestClient(app,follow_redirects=False)


def test_station_page_has_factual_ssr_and_safe_unique_metadata(database,monkeypatch):
    paths=seed_stations(database)
    client=site_client(database,monkeypatch)
    assert paths[1]=="/station-service/1/total-energies-aix-en-provence-13100"
    response=client.get(paths[1],headers={"Host":"spoof.example"})
    assert response.status_code==200
    assert "X-Robots-Tag" not in response.headers
    page=Metadata(response.text)
    assert page.canonical=="https://fuel.example"+paths[1]
    assert "spoof.example" not in response.text
    assert "Total Énergies" in page.title and "Aix-en-Provence" in page.title
    assert page.title!=Metadata(client.get(paths[2]).text).title
    assert page.tags["description"]!=Metadata(client.get(paths[2]).text).tags["description"]
    assert page.tags["og:title"]==page.title and page.tags["og:url"]==page.canonical
    assert page.tags["twitter:card"]=="summary_large_image"
    assert page.tags["og:image"]==page.tags["twitter:image"]=="https://fuel.example/static/img/icons/share-banner.png"
    assert 'content="noindex' not in response.text
    assert "<h1>Total Énergies à Aix-en-Provence (13100)</h1>" in response.text
    assert "1,599 €/L" in response.text and "Dernier prix déclaré" in response.text
    assert "1,488 €/L" not in response.text and "Rupture signalée" in response.text
    assert "1,899 €/L" in response.text and "Prix ancien" in response.text
    assert "<script>pompes</script>" not in response.text
    assert "&lt;script&gt;pompes&lt;/script&gt;" in response.text
    assert 'id="e10"' in response.text and 'id="gazole"' in response.text
    assert "daily-audience.js" in response.text and "audience-choice.js" in response.text
    gas,breadcrumb=page.ld[0]["@graph"]
    assert gas["@type"]=="GasStation" and gas["url"]==page.canonical
    assert gas["address"]["streetAddress"]=="1 avenue des <script>pompes</script>"
    assert gas["brand"]["name"]=="Total Énergies" and "offers" not in gas
    assert gas["geo"]["latitude"]==43.53 and "openingHours" not in gas
    assert breadcrumb["@type"]=="BreadcrumbList"
    assert client.get("/stations/1").json()["seo_path"]==paths[1]
    city=client.get("/prix-carburant/aix-en-provence/e10")
    assert paths[1]+"#e10" in city.text
    assert "/prix-carburant/aix-en-provence/e10" in response.text


def test_station_canonical_redirects_404_and_legacy_links(database,monkeypatch):
    paths=seed_stations(database)
    client=site_client(database,monkeypatch)
    for url in ("/station-service/1","/station-service/01/old","/station-service/1/old-name",
                paths[1]+"?fuel=e10", "/station-service/1?slug=total-energies-aix-en-provence-13100"):
        result=client.get(url)
        assert result.status_code==301
        assert result.headers["location"]==paths[1]
    for url in ("/station-service/999","/station-service/0","/station-service/invalid",
                "/station-service/9007199254740992"):
        result=client.get(url)
        assert result.status_code==404
        assert "noindex" in result.headers["x-robots-tag"]
        assert "Retour à la carte" in result.text
    # Existing shared URLs still open the map at the station and fuel.
    result=client.get("/station/1/e10")
    assert result.status_code==307 and result.headers["location"].startswith("/#fuel=E10")
    # Changed brand produces a new canonical slug while older URLs stay valid.
    with Session(database) as db:
        station=db.get(Station,1);station.brand_name="Avia";db.commit()
        new_path=station_path(station)
    result=client.get(paths[1])
    assert result.status_code==301 and result.headers["location"]==new_path
    assert client.get(new_path).status_code==200


def test_station_noindex_and_sitemap_match_stable_eligibility(database,monkeypatch):
    paths=seed_stations(database)
    client=site_client(database,monkeypatch)
    links=[n.text for n in ET.fromstring(client.get("/sitemap.xml").content).findall(".//{*}loc")]
    stations={link for link in links if "/station-service/" in link}
    assert stations=={"https://fuel.example"+paths[i] for i in [1,2,5]}
    assert len(links)==len(set(links))
    # A two-day ingestion gap and 10-day price are stale for purchase alerts,
    # but not a reason to oscillate search visibility.
    delayed=client.get(paths[5])
    assert "Prix ancien" in delayed.text and "x-robots-tag" not in delayed.headers
    for i in [3,4,6,7]:
        result=client.get(paths[i])
        assert result.status_code==200 and "noindex" in result.headers["x-robots-tag"]
        assert "noindex" in Metadata(result.text).tags["robots"]
    assert "1,599 €/L" not in client.get(paths[6]).text # future data cannot look current
    monkeypatch.setenv("PUBLIC_INDEXING_ENABLED","false")
    assert "noindex" in client.get(paths[1]).headers["x-robots-tag"]
    assert "Disallow: /" in client.get("/robots.txt").text


def test_sitemap_splits_and_station_page_uses_only_two_queries_cold(database,monkeypatch):
    paths=seed_stations(database)
    client=site_client(database,monkeypatch)
    counts=[]
    def capture(conn,cursor,statement,params,context,many):
        if statement.lstrip().upper().startswith("SELECT"):
            counts.append(statement)
    event.listen(database,"before_cursor_execute",capture)
    try:
        assert client.get(paths[1]).status_code==200
        assert len(counts)==2 # cold city catalog and station snapshot
        counts.clear()
        assert client.get(paths[1]).status_code==200
        assert len(counts)==1
    finally:
        event.remove(database,"before_cursor_execute",capture)
    monkeypatch.setattr(cities,"SITEMAP_LIMIT",3)
    index=ET.fromstring(client.get("/sitemap.xml").content)
    assert index.tag.endswith("sitemapindex")
    links=[]
    for node in index.findall(".//{*}loc"):
        path=node.text.replace("https://fuel.example","")
        part=client.get(path)
        assert part.status_code==200
        locs=[n.text for n in ET.fromstring(part.content).findall(".//{*}loc")]
        assert len(locs)<=3
        links.extend(locs)
    assert len(links)==len(set(links))
    assert {"https://fuel.example"+paths[i] for i in [1,2,5]}.issubset(links)
    assert client.get("/sitemaps/places/999.xml").status_code==404
