"""Geographic HTML crawl graph and backwards-compatible public URLs."""
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from sqlalchemy.orm import Session

from models import Station, StationFuelCurrent
from routes import cities
from tests.test_data_path import database
from tests.test_station_seo import Metadata, seed_stations, site_client


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.paths = set()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        href = attrs.get("href", "")
        if tag == "a" and href.startswith("/") and not href.startswith("//"):
            self.paths.add(urlsplit(href).path)


def add_towns(database):
    now = datetime.now(timezone.utc)
    with Session(database) as db:
        for i, ville, cp, dept, region, lat, lon in [
            (10, "Gardanne", "13120", "Bouches-du-Rhône", "Provence-Alpes-Côte d'Azur", 43.46, 5.47),
            (11, "Saint-Denis", "93200", "Seine-Saint-Denis", "Île-de-France", 48.93, 2.36),
            (12, "Saint-Denis", "97400", "La Réunion", "La Réunion", -20.88, 55.45),
            (13, "Commune sans région", "13000", "Bouches-du-Rhône", None, 43.30, 5.38),
            (14, "Commune isolée", "01000", None, None, 46.2, 5.2),
        ]:
            db.add(Station(id=i, ville=ville, cp=cp, departement=dept, region=region, latitude=lat,
                           longitude=lon, adresse="1 rue <script>test</script>", brand_name="Station Testée"))
            db.add(StationFuelCurrent(station_id=i, fuel_type="E10", price=1.6, is_sold=True,
                                     is_available=True, price_updated_at=now, source_seen_at=now))
        db.commit()


def test_public_sitemap_is_linked_from_home_without_javascript(database, monkeypatch):
    paths = seed_stations(database)
    add_towns(database)
    client = site_client(database, monkeypatch)
    sitemap = {urlsplit(node.text).path for node in ET.fromstring(client.get("/sitemap.xml").content).findall(".//{*}loc")}
    assert cities.FRANCE_HUB in sitemap and cities.DIRECTORY not in sitemap
    assert cities.region_path("provence-alpes-cote-d-azur") in sitemap
    assert cities.DIRECTORY + "/ville/saint-denis--la-reunion" in sitemap
    assert not any("non-renseigne" in path for path in sitemap)
    pending = ["/"]
    visited = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        page = client.get(path)
        assert page.status_code == 200, path
        visited.add(path)
        for link in Links(page.text).paths:
            if link in sitemap or link.startswith(cities.DIRECTORY):
                if link not in visited:
                    pending.append(link)
    assert sitemap <= visited, sorted(sitemap - visited)
    home = client.get("/")
    assert f'href="{cities.FRANCE_HUB}"' not in home.text
    assert '/overview' in Links(home.text).paths
    assert cities.FRANCE_HUB in Links(client.get("/overview").text).paths
    for route in [cities.region_path("provence-alpes-cote-d-azur"),
                  cities.department_path("provence-alpes-cote-d-azur", "bouches-du-rhone"),
                  cities.DIRECTORY + "/ville/saint-denis--la-reunion"]:
        page = client.get(route)
        meta = Metadata(page.text)
        assert page.status_code == 200 and meta.canonical == "https://fuel.example" + route
        assert meta.tags["og:url"] == meta.canonical
        assert "noindex" not in page.text and page.text.count("<h1>") == 1
        assert any(ld.get("@type") == "BreadcrumbList" for ld in meta.ld)
    dept = client.get(cities.department_path("provence-alpes-cote-d-azur", "bouches-du-rhone"))
    assert paths[1] in Links(dept.text).paths
    assert "Gardanne" in dept.text and "Commune sans région" in dept.text
    assert "<script>test</script>" not in dept.text
    city = client.get(cities.DIRECTORY + "/ville/aix-en-provence")
    assert "/prix-carburant/aix-en-provence/e10" in Links(city.text).paths
    assert paths[1] in Links(city.text).paths
    neighbour = client.get(paths[1])
    assert paths[2] in Links(neighbour.text).paths
    assert paths[1] not in Links(neighbour.text).paths
    single = client.get("/station-service/10/station-testee-gardanne-13120")
    assert single.status_code == 200 and paths[1] in Links(single.text).paths


def test_directory_404_canonical_and_indexing_switch(database, monkeypatch):
    seed_stations(database)
    client = site_client(database, monkeypatch)
    route = cities.DIRECTORY + "/ville/aix-en-provence"
    assert client.get(cities.DIRECTORY).headers["location"] == cities.FRANCE_HUB
    assert client.get(cities.DIRECTORY + "/ville/Aix-en-Provence").headers["location"] == route
    assert client.get(cities.DIRECTORY + "/ville/inconnue").status_code == 404
    assert client.get(cities.DIRECTORY + "/region/inconnue").status_code == 404
    assert client.get(cities.DIRECTORY + "/departement/inconnue/inconnu").status_code == 404
    monkeypatch.setenv("PUBLIC_INDEXING_ENABLED", "false")
    assert "noindex" in client.get(route).text
    assert "noindex" in client.get(route).headers["x-robots-tag"]
