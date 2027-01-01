from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Interaction, Station
from tests.test_data_path import database
from tests.test_station_reports import ADMIN, report_client


def test_region_map_uses_station_clicks_not_visitor_coordinates(database, monkeypatch):
    client = report_client(database, monkeypatch)
    client.headers.update({"Referer": "http://testserver/admin"})
    with Session(database) as db:
        first, second = db.scalars(select(Station).order_by(Station.id)).all()
        first.region = "Provence-Alpes-Côte d’Azur"
        second.region = "Ile-de-France"
        stamp = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)
        for kind, data, when in [
            ("stationClick", {"stationId": first.id, "latitude": 48.8, "longitude": 2.3}, stamp),
            ("stationClick", {"stationId": str(first.id)}, stamp),
            ("stationClick", {"stationId": second.id}, stamp),
            ("stationClick", {"stationId": "invalid"}, stamp),
            ("stationClick", {"latitude": 43.5, "longitude": 5.4}, stamp),
            ("stationClick", {"stationId": second.id}, datetime(2026, 12, 30, 12, tzinfo=timezone.utc)),
            ("geolocUsed", {"latitude": 43.5, "longitude": 5.4}, stamp),
            ("pageview", {"stationId": first.id}, stamp),
        ]:
            db.add(Interaction(user_id="private-fixture", type=kind, page="map", data=data, timestamp=when))
        db.commit()
    url = "/api/admin/station-regions?from=2026-12-31&to=2026-12-31"
    assert client.get(url).status_code == 401
    result = client.get(url, auth=ADMIN)
    assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
    assert result.json() == {"source": "consented_station_clicks", "total": 5, "unmapped": 2,
        "regions": [{"code": "93", "name": "Provence-Alpes-Côte d'Azur", "count": 2},
                    {"code": "11", "name": "Île-de-France", "count": 1}]}
    assert "private-fixture" not in result.text and "latitude" not in result.text
    empty = client.get("/api/admin/station-regions?from=2026-12-29&to=2026-12-29", auth=ADMIN).json()
    assert empty["total"] == empty["unmapped"] == 0 and not empty["regions"]
