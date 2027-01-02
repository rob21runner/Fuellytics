from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from tests.sitemap_helpers import sitemap_urls

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, update
from sqlalchemy.orm import Session

from benchmarks.baseline import fixture
from db import get_db
from fetch_data import fetch_and_store
from city_trend import observations
from models import Prix, Rupture, StationFuelCurrent
from routes import cities
from tests.test_data_path import database


class StationLinks(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.urls = []
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href", "")
        if tag == "a" and href.startswith("/#") and "&station=" in href:
            self.urls.append(href)


def town_client(database, monkeypatch):
    monkeypatch.setattr(cities, "catalog", cities.CityCatalog())
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://fuel.example")
    app = FastAPI()
    app.include_router(cities.router)

    def session():
        with Session(database) as db:
            yield db
    app.dependency_overrides[get_db] = session
    return TestClient(app)


def seed(database):
    data = fixture(5)
    now = datetime.now(timezone.utc)
    for row, name, postcode, department, longitude, price, age in zip(
        data["features"],
        ["Aix-en-Provence", "Aix-en-Provence", "Aix-en-Provence", "Saint-Denis", "Saint-Denis"],
        ["13100", "13090", "13100", "93200", "97400"],
        ["Bouches-du-Rhône"] * 3 + ["Seine-Saint-Denis", "La Réunion"],
        [5.43, 5.44, 5.45, 2.36, 55.45],
        [1.745, 1.455, 1.512, 1.600, 1.620],
        [2, 8, 1, 1, 1],
    ):
        row["geometry"]["coordinates"] = [longitude, 43.53 if longitude < 10 else -20.88]
        row["properties"].update(ville=name, cp=postcode, departement=department,
                                 adresse="<script>address</script>",
                                 e10_prix=price, e10_maj=(now-timedelta(days=age)).isoformat())
        if price != 1.512:
            row["properties"].pop("e10_rupture_type")
            row["properties"].pop("e10_rupture_debut")
    fetch_and_store(source=data, bind=database)


def test_city_prices_render_fresh_summaries_and_safe_map_links(database, monkeypatch):
    seed(database)
    client = town_client(database, monkeypatch)
    counts = []

    def capture(conn, cursor, statement, params, context, many):
        if statement.lstrip().upper().startswith("SELECT"):
            counts.append(statement)
    event.listen(database, "before_cursor_execute", capture)
    try:
        page = client.get("/prix-carburant/aix-en-provence/e10", headers={"Host": "spoof.example"})
        assert page.status_code == 200 and len(counts) == 2  # Cold city directory, then one station snapshot.
        counts.clear()
        assert client.get("/prix-carburant/aix-en-provence/e10").status_code == 200
        assert len(counts) == 1
    finally:
        event.remove(database, "before_cursor_execute", capture)
    assert 'href="https://fuel.example/prix-carburant/aix-en-provence/e10"' in page.text
    assert "spoof.example" not in page.text and "noindex" not in page.text
    assert "<dd>1,745 €/L</dd>" in page.text and "<dd>1,455 €/L</dd>" not in page.text
    assert "Prix ancien" in page.text and "Rupture" in page.text
    assert "<script>address</script>" not in page.text and "&lt;script&gt;" in page.text
    assert 'data-trend-url="/prix-carburant/aix-en-provence/e10/tendance"' in page.text
    links = StationLinks(page.text).urls
    assert [url.split("station=")[1] for url in links] == ["1", "2", "3"]
    assert all(url.startswith("/#fuel=E10&lat=") for url in links)
    assert "+01:00" in page.text or "+02:00" in page.text


def test_city_search_and_canonical_redirects_resolve_homonyms(database, monkeypatch):
    seed(database)
    client = town_client(database, monkeypatch)
    assert client.get("/prix-carburant", params={"q": "13100", "fuel": "sp98"}).url.path.endswith("/aix-en-provence/sp98")
    assert client.get("/prix-carburant", params={"q": "AIX-EN-PROVENCE"}).url.path.endswith("/aix-en-provence/e10")
    mixed = client.get("/prix-carburant/Aix-en-Provence/E10", follow_redirects=False)
    assert mixed.status_code == 308 and mixed.headers["location"] == "/prix-carburant/aix-en-provence/e10"
    choices = client.get("/prix-carburant/saint-denis/e10")
    assert choices.status_code == 200 and "noindex" in choices.text
    assert "/saint-denis--seine-saint-denis/e10" in choices.text and "/saint-denis--la-reunion/e10" in choices.text
    reunion = client.get("/prix-carburant", params={"q": "97400"})
    assert reunion.url.path.endswith("/saint-denis--la-reunion/e10")
    assert "1,620 €/L" in reunion.text and "1,600 €/L" not in reunion.text
    assert client.get("/prix-carburant/inexistante/e10").status_code == 404
    assert client.get("/prix-carburant/aix-en-provence/x").status_code == 404
    assert cities.slug("L’Haÿ-les-Roses") == cities.slug("L'Haÿ-les-Roses")


def test_sitemap_and_noindex_for_fuel_not_sold(database, monkeypatch):
    seed(database)
    with database.begin() as conn:
        conn.execute(update(StationFuelCurrent).where(StationFuelCurrent.fuel_type == "E85").values(is_sold=False))
    client = town_client(database, monkeypatch)
    links = sitemap_urls(client)
    assert "https://fuel.example/prix-carburant/aix-en-provence/e10" in links
    assert all(not link.endswith("/e85") for link in links)
    assert len(links) == len(set(links))
    page = client.get("/prix-carburant/aix-en-provence/e85")
    assert page.status_code == 200 and "noindex" in page.text and "Aucun prix récent" in page.text
    assert "Sitemap: https://fuel.example/sitemap.xml" in client.get("/robots.txt").text
    assert client.get("/static/sitemap.xml", follow_redirects=False).headers["location"] == "/sitemap.xml"


def test_trend_compares_matching_stations_and_excludes_reported_rupture_days(database, monkeypatch):
    seed(database)
    monkeypatch.setenv("PRICE_STALE_SECONDS", "604800")
    now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
    with Session(database) as db:
        db.execute(delete(Prix).where(Prix.carburant == "E10"))
        db.execute(delete(Rupture).where(Rupture.carburant == "E10"))
        for station_id, price in [(1, 1.800), (2, 1.400), (3, 1.600), (4, 1.210)]:
            row = db.get(StationFuelCurrent, (station_id, "E10"))
            row.price = price
            row.price_updated_at = row.source_seen_at = now
            row.is_available = True
            row.rupture_type = row.rupture_started_at = None
        for station_id, age, price in [(1, 8, 1.700), (1, 3, 1.760), (3, 8, 1.550), (4, 8, 1.400)]:
            db.add(Prix(station_id=station_id, carburant="E10", valeur=price, date_maj=now-timedelta(days=age)))
        db.add(Rupture(station_id=3, carburant="E10", type="temporaire",
                       debut=now-timedelta(days=6, hours=2), fin=now-timedelta(hours=23)))
        db.commit()
        city = cities.CityCatalog().read(db)[0]["aix-en-provence"]
        trend = observations(db, city, "E10", now=now)

    assert trend["periods"] == {"day": {"change": .040, "stations": 1}, "week": {"change": .075, "stations": 2}}
    assert trend["chart_stations"] == 1
    assert [point["date"] for point in trend["daily"]] == [f"2026-12-0{day}" for day in range(2, 9)]
    assert [point["price"] for point in trend["daily"]] == [1.700]*3 + [1.760]*3 + [1.800]


def test_city_trend_reports_no_comparable_data_and_validates_urls(database, monkeypatch):
    seed(database)
    client = town_client(database, monkeypatch)
    with database.begin() as conn:
        conn.execute(delete(Prix).where(Prix.carburant == "E10"))
    trend = client.get("/prix-carburant/aix-en-provence/e10/tendance")
    assert trend.status_code == 200 and trend.headers["cache-control"] == "public, max-age=60"
    assert trend.json() == {
        "periods": {period: {"change": None, "stations": 0} for period in ("day", "week")},
        "chart_stations": 0, "daily": [],
    }
    assert client.get("/prix-carburant/aix-en-provence/x/tendance").status_code == 404
    assert client.get("/prix-carburant/saint-denis/e10/tendance").status_code == 404


def test_trend_excludes_future_timestamps_even_with_comparable_history(database):
    seed(database)
    now = datetime.now(timezone.utc)
    with Session(database) as db:
        row = db.get(StationFuelCurrent, (1, "E10"))
        row.price_updated_at = now + timedelta(minutes=5)
        db.commit()
        city = cities.CityCatalog().read(db)[0]["aix-en-provence"]
        trend = observations(db, city, "E10", now=now)

    assert trend["periods"]["day"] == {"change": None, "stations": 0}
    assert trend["chart_stations"] == 0


def test_discovery_cities_explain_ranking_and_station_counts(database, monkeypatch):
    seed(database)
    client = town_client(database, monkeypatch)
    html = client.get("/prix-carburant").text
    assert "Villes avec le plus de stations" in html
    assert "nombre décroissant" in html and "ordre alphabétique" in html
    section = html.split("Villes avec le plus de stations", 1)[1]
    assert section.index("/prix-carburant/aix-en-provence/e10") < section.index("/prix-carburant/saint-denis--la-reunion/e10")
    assert section.index("/prix-carburant/saint-denis--la-reunion/e10") < section.index("/prix-carburant/saint-denis--seine-saint-denis/e10")
    assert "3 stations proposant E10" in section
    assert "1 station proposant E10" in section
    # The explicitly ranked section follows selected fuel, and search remains intact.
    assert "stations proposant SP98" in client.get("/prix-carburant?fuel=sp98").text
    assert client.get("/prix-carburant?q=13100").status_code == 200
