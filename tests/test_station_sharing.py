from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from benchmarks.baseline import fixture
from db import get_db
from fetch_data import fetch_and_store
from models import Station
from routes.sharing import router
from tests.test_data_path import database


def sharing_client(database):
    app = FastAPI()
    app.include_router(router)

    def session():
        with Session(database) as db:
            yield db
    app.dependency_overrides[get_db] = session
    return TestClient(app, follow_redirects=False)


def test_stable_link_resolves_current_display_position(database):
    fetch_and_store(source=fixture(1), bind=database)
    client = sharing_client(database)
    url = "/station/1/sp95"
    first = client.get(url)
    assert first.status_code == 307 and first.headers["Cache-Control"] == "no-store"
    original = urlsplit(first.headers["Location"])
    assert original.path == "/" and not original.netloc and not original.query
    assert parse_qs(original.fragment) == {
        "station": ["1"], "fuel": ["SP95"], "lat": ["48.850000"], "lon": ["2.350000"]
    }

    with database.begin() as conn:
        conn.execute(update(Station).where(Station.id == 1).values(latitude=48.851, longitude=2.352))
    changed = parse_qs(urlsplit(client.get(url).headers["Location"]).fragment)
    assert changed == {"station": ["1"], "fuel": ["SP95"], "lat": ["48.851000"], "lon": ["2.352000"]}
    assert client.get("/station/1/E10").status_code == 307  # A rupture remains shareable.


def test_bad_station_links_offer_a_way_back(database):
    client = sharing_client(database)
    for path in ("/station/900/e10", "/station/1/unknown"):
        response = client.get(path)
        assert response.status_code == 404
        assert "Retour à la carte" in response.text and "noindex" in response.text
        assert "Location" not in response.headers
    assert client.get("/station/9007199254740992/e10").status_code == 422
