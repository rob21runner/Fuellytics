"""Server-rendered station detail, independently crawlable from the map."""
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
from string import Template

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from db import get_db
import adsense
from fuel_data import DISPLAY_NAMES, FUELS, fuel_status
from map_links import map_url, usable_location
from models import Station, StationFuelCurrent
from public_pages import metadata, public_header, indexing_enabled
from routes import cities
from station_opening import opening_status, station_timezone
from station_seo import (PREFIX, clean, current_fresh, identity_complete, known_brand,
                         station_id, station_indexable, station_path)

router = APIRouter(tags=["public station pages"])
PAGE = Template((Path(__file__).resolve().parents[1] / "templates" / "station-page.html").read_text(encoding="utf-8"))
SCRIPTS = """<script src="/static/js/monetization.js?v=6"></script>
<script src="/static/js/audience-choice.js?v=2"></script>
<script src="/static/js/daily-audience.js?v=1" defer></script>"""

def json_ld(data):
    return '<script type="application/ld+json">' + json.dumps(
        data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c") + "</script>"

def render(title, description, body, canonical=None, indexable=False, status=200, structured=None, ad_markup=""):
    origin = cities.canonical_origin()
    meta = metadata(title, description, origin, canonical) if canonical else ""
    if canonical:
        # The existing 1200×630 branded PNG is accepted by social link previews.
        meta += ('<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
                 '<meta property="og:image:alt" content="Fuellytics, prix des carburants">'
                 '<meta name="twitter:image:alt" content="Fuellytics, prix des carburants">')
    if structured:
        meta += json_ld(structured)
    allowed = status == 200 and indexing_enabled() and indexable
    robots = "" if allowed else '<meta name="robots" content="noindex,follow">'
    content = PAGE.substitute(title=escape(title), description=escape(description), metadata=meta,
        robots=robots, header=public_header(PREFIX), body=body + ad_markup, scripts=SCRIPTS if status == 200 else "")
    if ad_markup:
        content = adsense.add_assets(content)
    headers = {"Cache-Control": "public, max-age=30" if status == 200 else "no-store"}
    if adsense.permitted_environment():
        headers.update({"Cache-Control": "private, no-store", "Vary": "Cookie", "Referrer-Policy": "strict-origin-when-cross-origin"})
    if not allowed:
        headers["X-Robots-Tag"] = "noindex, follow"
    return HTMLResponse(content, status_code=status, headers=headers)

def missing_station():
    return render("Station introuvable - Fuellytics", "Cette station ne figure pas dans les données disponibles.",
        '<h1>Station introuvable</h1><p>Cette station ne figure pas dans les données disponibles.</p>'
        '<a class="city-map" href="/">Retour à la carte</a>', status=404)

def station_city(station, db):
    # Existing city catalog already handles homonymous municipalities.
    place = (station.ville, station.cp, station.departement or "")
    by_slug, _ = cities.catalog.read(db)
    return next((city for city in by_slug.values() if place in city.localities), None)

def location_label(station):
    return " ".join(filter(None, (clean(station.cp), clean(station.ville))))

def station_name(station):
    return clean(station.brand_name) if known_brand(station) else "Station-service"

def price_text(price):
    return f"{price:.3f}".replace(".", ",") + " €/L"

def time_markup(value, station, now, label):
    if value is None or value > now:
        return ""
    local = value.astimezone(station_timezone(station.cp))
    return f'<time datetime="{local.isoformat()}">{escape(label)} : {local:%d/%m/%Y à %H:%M}</time>'

def price_item(station, status, now):
    from math import isfinite
    fuel = status["fuel"]
    price = status["price"]
    updated = status["price_updated_at"]
    seen = status["source_seen_at"]
    dated = updated is not None and updated <= now and seen is not None and seen <= now
    eligible = current_fresh(status, now)
    priced = dated and price is not None and isfinite(price) and price > 0
    if status["rupture_type"]:
        state = "Rupture au dernier relevé" if status["data_stale"] or seen is None or seen > now else "Rupture signalée"
        state_class = "warning"
        show_price = False
        time = time_markup(status["rupture_started_at"], station, now, "Depuis")
    elif status["available"] and priced:
        show_price = True
        state_class = "fresh" if eligible else "warning"
        state = "Prix récent, disponible" if eligible else "Prix ancien ou disponibilité à vérifier"
        time = time_markup(updated, station, now, "Dernier prix déclaré")
    else:
        state, state_class, show_price, time = "Prix ou disponibilité inconnus", "warning", False, ""
    price_label = f'<strong class="station-price-value">{price_text(price)}</strong>' if show_price else ""
    action = ""
    if usable_location(station.latitude, station.longitude):
        href = map_url(fuel, station.latitude, station.longitude, station.id)
        action = f'<a class="station-price-map" href="{escape(href, quote=True)}" aria-label="Voir {DISPLAY_NAMES[fuel]} sur la carte">Carte</a>'
    return (f'<li class="station-price-item" id="{fuel.lower()}"><div><h3 class="station-fuel-title">{DISPLAY_NAMES[fuel]}</h3>'
            f'{price_label}<div class="station-price-state {state_class}">{state}</div>{time}</div>{action}</li>')

def structured_data(station, city, canonical, preferred):
    # Publish only known values; no reviews, product offers or invented hours.
    if not identity_complete(station):
        return None
    base = cities.canonical_origin()
    address = {"@type": "PostalAddress", "streetAddress": clean(station.adresse),
               "postalCode": clean(station.cp), "addressLocality": clean(station.ville)}
    if station.departement:
        address["addressRegion"] = clean(station.departement)
    if not clean(station.cp).startswith("97"):
        address["addressCountry"] = "FR"
    url = base + canonical
    data = {"@context": "https://schema.org", "@graph": [
        {"@type": "GasStation", "@id": url + "#station", "name": f"{station_name(station)} - {location_label(station)}",
         "url": url, "address": address, "geo": {"@type": "GeoCoordinates", "latitude": station.latitude,
         "longitude": station.longitude}, "brand": {"@type": "Brand", "name": station_name(station)}},
    ]}
    trail = [{"@type": "ListItem", "position": 1, "name": "France", "item": base + cities.FRANCE_HUB}]
    if city is not None:
        trail.append({"@type": "ListItem", "position": 2, "name": city.name,
                      "item": base + cities.directory_city_path(city)})
    trail.append({"@type": "ListItem", "position": len(trail) + 1, "name": station_name(station), "item": url})
    data["@graph"].append({"@type": "BreadcrumbList", "itemListElement": trail})
    return data

@router.get("/station-service/{raw_id}", include_in_schema=False)
@router.get("/station-service/{raw_id}/{slug}", include_in_schema=False)
def public_station(request: Request, raw_id: str, slug: str | None = None, db: Session = Depends(get_db)):
    identifier = station_id(raw_id)
    if identifier is None:
        return missing_station()

    current = StationFuelCurrent
    # Current prices plus identity in one committed read. No historical or
    # geocoding lookups, no per-fuel requests.
    rows = db.execute(select(Station, current).outerjoin(current,
        and_(current.station_id == Station.id, current.fuel_type.in_(FUELS))).where(Station.id == identifier)).all()
    if not rows:
        return missing_station()
    station = rows[0][0]
    canonical = station_path(station)
    if canonical != request.url.path or request.url.query:
        return RedirectResponse(canonical, status_code=301, headers={"Cache-Control": "public, max-age=300"})
    now = datetime.now(timezone.utc)
    statuses = [fuel_status(row, now) for _, row in rows if row is not None and row.is_sold]
    statuses.sort(key=lambda status: FUELS.index(status["fuel"]))
    indexable = station_indexable(station, statuses, now)
    brand = station_name(station)
    place = location_label(station)
    street = clean(station.adresse)
    # Prefer the searchable locality over an excessively long address in title.
    # The official ID makes metadata unambiguous for same-brand local stations.
    title = f"Prix carburant {brand} à {clean(station.ville) or place or 'cette station'} · {identifier} | Fuellytics"
    ordered_fuels = [status["fuel"] for status in statuses if current_fresh(status, now)]
    preferred = ordered_fuels[0] if ordered_fuels else statuses[0]["fuel"] if statuses else "E10"
    fuel_names = ", ".join(DISPLAY_NAMES[status["fuel"]] for status in statuses)
    description = f"Prix des carburants {brand} à {place or 'cette station'}"
    if street:
        description += f", {street}"
    description += ". "
    if fuel_names:
        description += f"{fuel_names}. "
    description += f"Disponibilité et dates des relevés officiels sur Fuellytics. Station {identifier}."
    city = station_city(station, db) if station.ville and station.cp else None
    crumb = '<a href="/prix-carburant">France</a>'
    if city is not None:
        crumb += f'<span aria-hidden="true">/</span><a href="{cities.directory_city_path(city)}">{escape(city.name)}</a>'
    crumb += f'<span aria-hidden="true">/</span><span aria-current="page">{escape(brand)}</span>'
    city_name = clean(station.ville)
    postcode = clean(station.cp)
    headline = f"{brand} à {city_name}" + (f" ({postcode})" if postcode else "") if city_name else f"{brand} – station {identifier}"
    body = (f'<nav class="station-crumbs" aria-label="Fil d’Ariane">{crumb}</nav>'
            f'<section class="station-identity-card"><p class="station-kicker">Prix des carburants</p><h1>{escape(headline)}</h1>')
    if street or place:
        body += f'<address>{escape(" · ".join(filter(None, (street, place))))}</address>'
    if not known_brand(station):
        body += "<p>Enseigne non confirmée.</p>"
    opening = opening_status(station, now=now)
    body += f'<p class="station-opening">{escape(opening["opening_label"])}</p>'
    if usable_location(station.latitude, station.longitude):
        body += f'<a class="city-map" href="{escape(map_url(preferred, station.latitude, station.longitude, station.id))}">Ouvrir cette station sur la carte</a>'
    else:
        body += "<p>La position de la station est indisponible.</p>"
    body += '</section><h2>Prix et disponibilité des carburants</h2>'
    if statuses:
        body += '<ul class="station-price-list">' + "".join(price_item(station, status, now) for status in statuses) + "</ul>"
    else:
        body += "<p>Aucun carburant ni prix ne figure actuellement dans les données de cette station.</p>"
    if city is not None:
        body += '<h2>Comparer avec les stations de la ville</h2><nav aria-label="Prix par carburant dans la ville" class="station-citys">'
        for fuel in FUELS:
            if city.fuels.get(fuel):
                body += f'<a class="station-city-link" href="{cities.city_url(city, fuel)}">{DISPLAY_NAMES[fuel]} à {escape(city.name)}</a>'
        body += "</nav>"
        neighbours = cities.nearby_station_links(station, city)
        if neighbours:
            body += '<h2>Autres stations proches</h2>' + cities.station_links(neighbours, preserve_order=True)
        body += f'<p><a class="directory-entry" href="{cities.directory_city_path(city)}">Toutes les stations à {escape(city.name)}</a></p>'
    osm_brand = clean(station.brand_source).startswith("osm:")
    osm_location = clean(station.location_source) == "osm" or clean(station.location_source).startswith("manual:osm:")
    osm_credit = ' <a href="https://www.openstreetmap.org/copyright">Enseignes/positions : © contributeurs OpenStreetMap.</a>' if osm_brand or osm_location else ""
    body += ('<p class="station-source">Données de prix et d’horaires : '
             '<a href="https://www.prix-carburants.gouv.fr/">site gouvernemental des prix des carburants</a>. '
             'Les enseignes et positions peuvent être enrichies. Les prix et disponibilités peuvent changer avant votre arrivée. '
             f'Identifiant de station : {identifier}.{osm_credit}</p>')
    return render(title, description, body, canonical, indexable,
                  structured=structured_data(station, city, canonical, preferred),
                  ad_markup=adsense.placement_markup(request, db, "station") if indexable else "")
