"""Durable public station links resolved with current display coordinates."""
from html import escape

from fastapi import APIRouter, Depends, Path
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from fuel_data import FUELS
from map_links import map_url, usable_location
from models import Station

router = APIRouter(tags=["station sharing"])


def missing_station(message):
    return HTMLResponse(f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Station introuvable – Fuellytics</title>
<link rel="stylesheet" href="/static/css/city-prices.css?v=1"></head>
<body><main class="city-shell"><h1>Station introuvable</h1>
<p>{escape(message)}</p><a class="city-map" href="/">Retour à la carte</a></main></body></html>""",
                        status_code=404, headers={"Cache-Control": "no-store"})


@router.get("/station/{station_id}/{fuel}")
def shared_station(station_id: int = Path(gt=0, le=9007199254740991),
                   fuel: str = Path(min_length=2, max_length=8), db: Session = Depends(get_db)):
    fuel = fuel.upper()
    if fuel not in FUELS:
        return missing_station("Le carburant indiqué dans ce lien est inconnu.")
    position = db.execute(select(Station.latitude, Station.longitude).where(Station.id == station_id)).one_or_none()
    if position is None:
        return missing_station("Cette station ne figure plus dans les données disponibles.")
    if not usable_location(*position):
        return missing_station("La position de cette station est indisponible.")
    return RedirectResponse(map_url(fuel, *position, station_id=station_id), status_code=307,
                            headers={"Cache-Control": "no-store"})
