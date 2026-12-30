"""Server-rendered city prices based on the government station locality."""
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from math import isfinite
from pathlib import Path
import re
from statistics import median, mean
from string import Template
from threading import Lock
from time import monotonic
from unicodedata import normalize
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path as URLPath, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.orm import Session

from db import get_db
import adsense
from audience_counts import schedule as count_page
from city_trend import observations
from fuel_data import DISPLAY_NAMES, FUELS, fuel_status, price_alert_eligible
from map_links import map_url, usable_location
from models import Station, StationFuelCurrent
from monetization import public_url
from public_pages import metadata, public_header, indexing_enabled
from station_opening import opening_status
from station_seo import station_path, station_sitemap_paths

router = APIRouter(tags=["city prices"])
PARIS = ZoneInfo("Europe/Paris")
CATALOG_SECONDS = 300
PAGE = Template((Path(__file__).resolve().parents[1] / "templates" / "city-prices.html").read_text(encoding="utf-8"))
DEPARTMENT = func.coalesce(Station.departement, "")


def slug(value):
    plain = normalize("NFKD", value.casefold().replace("œ", "oe").replace("æ", "ae").replace("’", "'"))
    ascii_text = plain.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")


@dataclass
class City:
    key: str
    department: str
    canonical: str = ""
    names: Counter = field(default_factory=Counter)
    fuels: Counter = field(default_factory=Counter)
    localities: set = field(default_factory=set)

    @property
    def name(self):
        return self.names.most_common(1)[0][0]

    @property
    def postcodes(self):
        return sorted({postcode for _, postcode, _ in self.localities})


class CityCatalog:
    def __init__(self):
        self.lock = Lock()
        self.at = -float("inf")
        self.by_slug = {}
        self.by_name = {}

    def read(self, db):
        with self.lock:
            if monotonic() - self.at < CATALOG_SECONDS:
                return self.by_slug, self.by_name
            current = StationFuelCurrent
            query = select(Station.ville, Station.cp, DEPARTMENT, current.fuel_type, func.count()).select_from(
                Station).outerjoin(current, and_(current.station_id == Station.id, current.is_sold.is_(True))).where(
                    Station.ville.is_not(None), Station.cp.is_not(None)).group_by(
                        Station.ville, Station.cp, DEPARTMENT, current.fuel_type)
            groups = {}
            for name, postcode, department, fuel, count in db.execute(query):
                key = slug(name)
                if not key or len(key) > 100 or not re.fullmatch(r"[0-9]{5}", postcode):
                    continue
                city = groups.setdefault((key, slug(department)), City(key, department))
                city.names[name.strip()] += count
                city.localities.add((name, postcode, department))
                if fuel in FUELS:
                    city.fuels[fuel] += count

            by_slug, by_name = {}, {}
            for (key, _), city in sorted(groups.items()):
                by_name.setdefault(key, []).append(city)
            for key, cities in by_name.items():
                for city in cities:
                    # The double hyphen keeps a disambiguator distinct from a city name.
                    suffix = slug(city.department) or city.postcodes[0]
                    city.canonical = key if len(cities) == 1 else f"{key}--{suffix}"
                    by_slug[city.canonical] = city
            self.by_slug, self.by_name = by_slug, by_name
            self.at = monotonic()
            return by_slug, by_name


catalog = CityCatalog()


def city_url(city, fuel):
    return f"/prix-carburant/{city.canonical}/{fuel.lower()}"


def canonical_origin():
    base = public_url()
    try:
        parsed = urlsplit(base)
        if (parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and
                not parsed.password and not parsed.path and not parsed.query and not parsed.fragment):
            return base
    except ValueError:
        pass
    return "http://127.0.0.1:8010"


def render(title, description, body, canonical=None, indexable=True, status=200, city="", ad_markup=""):
    html = PAGE.substitute(
        title=escape(title), description=escape(description), body=body + ad_markup, city=escape(city), header=public_header("/prix-carburant"),
        canonical=metadata(title,description,canonical_origin(),canonical) if canonical else "",
        robots="" if indexable else '<meta name="robots" content="noindex,follow">'
    )
    if status == 200:
        html = html.replace("</head>", '<link rel="stylesheet" href="/static/css/audience-choice.css?v=4"></head>').replace("</body>", '<script src="/static/js/audience-choice.js?v=2"></script><script src="/static/js/daily-audience.js?v=1" defer></script></body>')
    if ad_markup:
        html = adsense.add_assets(html)
    headers = {"Cache-Control": "public, max-age=30" if status == 200 else "no-store"}
    if adsense.permitted_environment():
        headers.update({"Cache-Control": "private, no-store", "Vary": "Cookie", "Referrer-Policy": "strict-origin-when-cross-origin"})
    return HTMLResponse(html, status_code=status, headers=headers)


def search_form(search="", fuel="E10"):
    options = "".join(
        f'<option value="{code.lower()}"{" selected" if code == fuel else ""}>{name}</option>'
        for code, name in DISPLAY_NAMES.items()
    )
    return f"""
        <form class="city-search" action="/prix-carburant" method="get" role="search">
            <label>Ville ou code postal
                <input type="search" name="q" value="{escape(search)}" maxlength="90"
                       placeholder="Ex. Aix-en-Provence ou 13100" required>
            </label>
            <label>Carburant <select name="fuel">{options}</select></label>
            <button type="submit">Rechercher</button>
        </form>"""


def choices(cities, fuel, searched=False):
    items = []
    for city in cities:
        codes = ", ".join(city.postcodes[:4])
        if len(city.postcodes) > 4:
            codes += "…"
        details = " · ".join(filter(None, (city.department, codes)))
        path = city_url(city, fuel) + ("#recherche" if searched else "")
        items.append(f'<li><a href="{path}"><strong>{escape(city.name)}</strong>'
                     f'<small>{escape(details)}</small></a></li>')
    return '<ul class="city-links">' + "".join(items) + "</ul>"


@router.get("/prix-carburant", response_class=HTMLResponse)
def search_cities(background: BackgroundTasks, q: str = Query("", max_length=90), fuel: str = Query("e10", max_length=8),
                  db: Session = Depends(get_db)):
    fuel = fuel.upper()
    if fuel not in FUELS:
        return missing_city("Carburant inconnu.")
    canonical, names = catalog.read(db)
    q = q.strip()
    key = slug(q)
    if q:
        if re.fullmatch(r"[0-9]{5}", q):
            matches = [city for city in canonical.values() if q in city.postcodes]
        else:
            exact = names.get(key, [])
            matches = exact or ([city for city in canonical.values() if city.key.startswith(key)] if key else [])
        if len(matches) == 1 and (matches[0].key == key or q in matches[0].postcodes):
            return RedirectResponse(city_url(matches[0], fuel) + "#recherche", status_code=303)
        heading = "Villes trouvées" if matches else "Aucune ville trouvée"
    else:
        matches = [city for city in canonical.values() if city.fuels.get(fuel)]
        matches.sort(key=lambda city: (-city.fuels[fuel], city.canonical))
        heading = "Villes à découvrir"
    body = ('<h1>Prix des carburants par ville</h1>' + search_form(q, fuel) +
            f'<h2>{heading}</h2>' + choices(matches[:24], fuel, searched=bool(q)))
    if len(matches) > 24 and q:
        body += "<p>Précisez le nom ou le code postal pour affiner la recherche.</p>"
    count_page(background,db,"city")
    return render("Prix des carburants par ville – Fuellytics",
                  "Comparez les prix et les disponibilités par ville ou code postal.",
                  body, canonical="/prix-carburant" if not q and fuel == "E10" else None,
                  indexable=not q and fuel == "E10")


def missing_city(message):
    return render("Page de prix introuvable – Fuellytics", message,
                  f"<h1>Page de prix introuvable</h1><p>{escape(message)}</p>" + search_form(),
                  indexable=False, status=404)


def price_text(price):
    return f"{price:.3f}".replace(".", ",") + " €/L"


def price_row(station, status, fuel, rank):
    price = status["price"]
    priced = price is not None and isfinite(price) and price > 0
    if status["rupture_type"]:
        state = "Rupture au dernier relevé" if status["data_stale"] else "Rupture"
        price_label = ""
    elif status["available"] and priced:
        state = "Disponible"
        if status["data_stale"]:
            state = "Disponibilité à vérifier"
        if status["price_stale"]:
            state = "Prix ancien · Disponibilité à vérifier" if status["data_stale"] else "Prix ancien"
        price_label = price_text(price)
    else:
        state, price_label = "Disponibilité inconnue", ""

    updated = status["price_updated_at"]
    time = ""
    if price_label and updated:
        local = updated.astimezone(PARIS)
        time = f'<time datetime="{local.isoformat()}">{local:%d/%m/%Y à %H:%M}</time>'
    name = escape(station.brand_name or "Station-service")
    address = escape(" · ".join(filter(None, (station.adresse, station.cp))))
    if usable_location(station.latitude, station.longitude):
        href = map_url(fuel, station.latitude, station.longitude, station.id)
        name = f'<a href="{escape(href)}">{name}<span class="sr-only"> sur la carte</span></a>'
    detail_href = station_path(station) + "#" + fuel.lower()
    detail_link = f'<a class="station-detail-link" href="{escape(detail_href, quote=True)}">Prix et détails de la station</a>'
    opening = opening_status(station)
    hours = escape(opening["opening_label"] or "") if opening["opening_state"] != "unknown" else ""
    return f"""
        <li class="city-station">
            <div><h3>{name}</h3><span>{address}</span><small>{hours}</small>{detail_link}</div>
            <div class="city-station-price"><strong>{price_label}</strong>
                <span class="city-state state-{rank}">{state}</span>{time}</div>
        </li>"""


@router.get("/prix-carburant/{name}/{fuel}", response_class=HTMLResponse)
def city_prices(request: Request, background: BackgroundTasks, name: str = URLPath(max_length=180), fuel: str = URLPath(max_length=8),
                db: Session = Depends(get_db)):
    code = fuel.upper()
    if code not in FUELS:
        return missing_city("Carburant inconnu.")
    by_slug, by_name = catalog.read(db)
    key = "--".join(slug(part) for part in name.split("--"))
    city = by_slug.get(key)
    if city is None:
        if key in by_name:
            return RedirectResponse("/prix-carburant?" + urlencode({"q": key, "fuel": code.lower()}), status_code=303)
        return missing_city("Cette ville ne figure pas dans les données des stations.")
    canonical = city_url(city, code)
    if name != city.canonical or fuel != code.lower():
        return RedirectResponse(canonical, status_code=308)

    current = StationFuelCurrent
    rows = db.execute(select(Station, current).outerjoin(
        current, and_(current.station_id == Station.id, current.fuel_type == code)
    ).where(tuple_(Station.ville, Station.cp, DEPARTMENT).in_(sorted(city.localities)))).all()
    if not rows:
        return missing_city("Cette ville ne figure plus dans les données des stations.")
    stations, coords = [], []
    now = datetime.now(timezone.utc)
    for station, row in rows:
        if usable_location(station.latitude, station.longitude):
            coords.append((station.latitude, station.longitude))
        if row is None or not row.is_sold:
            continue
        status = fuel_status(row, now=now)
        eligible = price_alert_eligible(status)
        rank = 0 if eligible else 1 if status["available"] and not status["rupture_type"] else 2
        stations.append((rank, status["price"] if eligible else float("inf"), station, status))
    stations.sort(key=lambda item: (item[0], item[1], item[2].id))
    prices = [price for rank, price, _, _ in stations if rank == 0]
    center = (median(lat for lat, _ in coords), median(lon for _, lon in coords)) if coords else (None, None)
    label = DISPLAY_NAMES[code]
    fuel_name = f"de l’{label}" if code in {"E10", "E85"} else f"du {label}"
    title = f"Prix {fuel_name} à {city.name}"
    description = f"Comparez les prix {fuel_name}, les horaires et les ruptures à {city.name}."
    fuel_links = []
    for kind in FUELS:
        if kind == code or kind in city.fuels:
            selected = ' aria-current="page"' if code == kind else ""
            fuel_links.append(f'<a href="{city_url(city, kind)}"{selected}>{DISPLAY_NAMES[kind]}</a>')
    body = (f"<h1>{escape(title)}</h1><p class=\"city-department\">{escape(city.department)}</p>"
            f'<nav class="city-fuels" aria-label="Carburants">{"".join(fuel_links)}</nav>'
            f'<a class="city-map" href="{escape(map_url(code, *center))}">Voir sur la carte</a>')
    if prices:
        body += (f'<dl class="city-summary"><div><dt>Prix le plus bas</dt><dd>{price_text(prices[0])}</dd></div>'
                 f'<div><dt>Moyenne des prix récents disponibles</dt><dd>{price_text(mean(prices))}</dd></div>'
                 f'<div><dt>Stations avec un prix récent disponible</dt><dd>{len(prices)}</dd></div></dl>')
    else:
        body += "<p>Aucun prix récent et disponible pour ce carburant dans cette ville.</p>"
    if prices:
        body += (f'<details class="city-trend" data-trend-url="{canonical}/tendance">'
                 '<summary>Tendance locale</summary><div class="city-trend-content"></div></details>')
    if stations:
        body += '<h2>Stations</h2><ul class="city-stations">' + "".join(
            price_row(station, status, code, rank) for rank, _, station, status in stations
        ) + "</ul>"
    body += '<p class="city-source">Prix et disponibilités issus des données gouvernementales.</p>'
    count_page(background,db,"city")
    return render(f"{title} – Fuellytics", description, body, canonical, indexable=bool(stations), city=city.canonical,
                  ad_markup=adsense.placement_markup(request, db, "city") if prices else "")


@router.get("/prix-carburant/{name}/{fuel}/tendance")
def city_trend(response: Response, name: str = URLPath(max_length=180), fuel: str = URLPath(max_length=8),
               db: Session = Depends(get_db)):
    code = fuel.upper()
    if code not in FUELS:
        raise HTTPException(404, "Carburant inconnu.")
    city = catalog.read(db)[0].get(name)
    if city is None:
        raise HTTPException(404, "Ville introuvable.")
    response.headers["Cache-Control"] = "public, max-age=60"
    return observations(db, city, code)


SITEMAP_LIMIT = 45000
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"

def sitemap_paths(db):
    city_map, _ = catalog.read(db)
    paths = ["/", "/overview", "/about", "/prix-carburant"]
    paths.extend(city_url(city, fuel) for city in city_map.values() for fuel in FUELS if city.fuels.get(fuel))
    paths.extend(station_sitemap_paths(db))
    return list(dict.fromkeys(paths))

def xml_response(root):
    return Response(ET.tostring(root, encoding="utf-8", xml_declaration=True), media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=300"})

def sitemap_urls(paths):
    root = ET.Element("urlset", xmlns=SITEMAP_NS)
    origin = canonical_origin()
    for path in paths:
        ET.SubElement(ET.SubElement(root, "url"), "loc").text = origin + path
    return xml_response(root)

@router.get("/sitemap.xml", include_in_schema=False)
def sitemap(db: Session = Depends(get_db)):
    paths = sitemap_paths(db)
    if len(paths) <= SITEMAP_LIMIT:
        return sitemap_urls(paths)
    root = ET.Element("sitemapindex", xmlns=SITEMAP_NS)
    origin = canonical_origin()
    for page in range((len(paths) + SITEMAP_LIMIT - 1) // SITEMAP_LIMIT):
        ET.SubElement(ET.SubElement(root, "sitemap"), "loc").text = f"{origin}/sitemaps/places/{page + 1}.xml"
    return xml_response(root)

@router.get("/sitemaps/places/{page}.xml", include_in_schema=False)
def sitemap_part(page: int, db: Session = Depends(get_db)):
    if page <= 0:
        raise HTTPException(404, "Sitemap introuvable")
    paths = sitemap_paths(db)
    start = (page - 1) * SITEMAP_LIMIT
    if len(paths) <= SITEMAP_LIMIT or start >= len(paths):
        raise HTTPException(404, "Sitemap introuvable")
    return sitemap_urls(paths[start:start + SITEMAP_LIMIT])

@router.get("/static/sitemap.xml", include_in_schema=False)
def old_sitemap():
    return RedirectResponse("/sitemap.xml", status_code=308)


@router.get("/robots.txt", include_in_schema=False)
def robots():
    rules = "Disallow: /admin\nDisallow: /account\nDisallow: /billing\nDisallow: /api/admin/" if indexing_enabled() else "Disallow: /"
    return Response(f"User-agent: *\n{rules}\nSitemap: {canonical_origin()}/sitemap.xml\n",
                    media_type="text/plain")
