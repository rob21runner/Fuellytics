"""Server-rendered city prices based on the government station locality."""
from collections import Counter, defaultdict
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from math import asin, cos, isfinite, radians, sin, sqrt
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
from station_seo import clean, known_brand, station_path, station_sitemap_paths

router = APIRouter(tags=["city prices"])
PARIS = ZoneInfo("Europe/Paris")
CATALOG_SECONDS = 300
PAGE = Template((Path(__file__).resolve().parents[1] / "templates" / "city-prices.html").read_text(encoding="utf-8"))
DEPARTMENT = func.coalesce(Station.departement, "")


def slug(value):
    plain = normalize("NFKD", value.casefold().replace("œ", "oe").replace("æ", "ae").replace("’", "'"))
    ascii_text = plain.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")


FRANCE_HUB = "/prix-carburant"
DIRECTORY = FRANCE_HUB + "/france"
UNKNOWN = "non-renseigne"


@dataclass(frozen=True)
class StationLink:
    id: int
    brand_name: str
    ville: str
    cp: str
    adresse: str
    region: str
    latitude: float | None
    longitude: float | None


@dataclass
class City:
    key: str
    department: str
    canonical: str = ""
    names: Counter = field(default_factory=Counter)
    fuels: Counter = field(default_factory=Counter)
    localities: set = field(default_factory=set)
    stations: dict = field(default_factory=dict)
    region: str = ""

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
        self.geography = {}

    def read(self, db):
        with self.lock:
            if monotonic() - self.at < CATALOG_SECONDS:
                return self.by_slug, self.by_name
            current = StationFuelCurrent
            query = select(Station.id, Station.brand_name, Station.ville, Station.cp, DEPARTMENT,
                           Station.adresse, Station.region, Station.latitude, Station.longitude, current.fuel_type).select_from(
                Station).outerjoin(current, and_(current.station_id == Station.id, current.is_sold.is_(True))).where(
                    Station.ville.is_not(None), Station.cp.is_not(None)).order_by(Station.id)
            # Current fuel has a unique station/fuel primary key. Avoid aggregate
            # over full addresses and repeat only the bounded six rows per station.
            groups = {}
            for sid, brand, name, postcode, department, address, region, lat, lon, fuel in db.execute(query):
                key = slug(name)
                if not key or len(key) > 100 or not re.fullmatch(r"[0-9]{5}", postcode):
                    continue
                city = groups.setdefault((key, slug(department)), City(key, department))
                city.names[name.strip()] += 1
                city.localities.add((name, postcode, department))
                city.stations.setdefault(sid, StationLink(sid, brand, name, postcode, address, region, lat, lon))
                if fuel in FUELS:
                    city.fuels[fuel] += 1

            by_slug, by_name = {}, {}
            for (key, _), city in sorted(groups.items()):
                by_name.setdefault(key, []).append(city)
            for key, cities in by_name.items():
                for city in cities:
                    # The double hyphen keeps a disambiguator distinct from a city name.
                    suffix = slug(city.department) or city.postcodes[0]
                    city.canonical = key if len(cities) == 1 else f"{key}--{suffix}"
                    by_slug[city.canonical] = city
            # Use only source geography; infer missing region from an unambiguous
            # department already present in the same catalogue, never from IP/GPS.
            region_by_department = defaultdict(dict)
            for city in by_slug.values():
                for station in city.stations.values():
                    if slug(station.region or "") and slug(city.department):
                        region_by_department[slug(city.department)][slug(station.region)] = clean(station.region)
            geography = {}
            for city in by_slug.values():
                region_names = Counter(clean(station.region) for station in city.stations.values() if slug(station.region or ""))
                known = region_by_department.get(slug(city.department), {})
                city.region = region_names.most_common(1)[0][0] if region_names else (next(iter(known.values())) if len(known) == 1 else "")
                rkey, dkey = slug(city.region) or UNKNOWN, slug(city.department) or UNKNOWN
                region = geography.setdefault(rkey, {"label": city.region or "Région non renseignée", "departments": {}})
                dept = region["departments"].setdefault(dkey, {"label": clean(city.department) or "Département non renseigné", "cities": []})
                dept["cities"].append(city)
            self.by_slug, self.by_name = by_slug, by_name
            self.geography = geography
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


def render(title, description, body, canonical=None, indexable=True, status=200, city="", ad_markup="", structured=""):
    html = PAGE.substitute(
        title=escape(title), description=escape(description), body=body + ad_markup, city=escape(city), header=public_header("/prix-carburant"),
        canonical=(metadata(title,description,canonical_origin(),canonical) + structured) if canonical else "",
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
        count = city.fuels.get(fuel, 0)
        coverage = f"{count} station{'s' if count != 1 else ''} proposant {DISPLAY_NAMES[fuel]}"
        codes = ", ".join(city.postcodes[:4])
        if len(city.postcodes) > 4:
            codes += "…"
        details = " · ".join(filter(None, (city.department, codes)))
        path = city_url(city, fuel) + ("#recherche" if searched else "")
        items.append(f'<li><a href="{path}"><strong>{escape(city.name)}</strong>'
                     f'<small>{escape(details)}</small><small class="city-card-count">{escape(coverage)}</small></a></li>')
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
        heading = "Villes avec le plus de stations"
    explanation = (f'<p class="city-ranking-note">Les {min(24, len(matches))} villes comptant le plus de stations proposant {escape(DISPLAY_NAMES[fuel])}, classées par nombre décroissant. En cas d’égalité, par ordre alphabétique.</p>' if not q and matches else "")
    body = ('<h1>Prix des carburants par ville</h1>' + search_form(q, fuel) +
            (france_sections(catalog.geography) if not q else '<p><a href="/prix-carburant">Explorer les régions de France</a></p>') +
            f'<h2>{heading}</h2>' + explanation + choices(matches[:24], fuel, searched=bool(q)))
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


def directory_city_path(city):
    return f"{DIRECTORY}/ville/{city.canonical}"


def region_path(key):
    return f"{DIRECTORY}/region/{key}"


def department_path(rkey, dkey):
    return f"{DIRECTORY}/departement/{rkey}/{dkey}"


def city_trail(city):
    rkey, dkey = slug(city.region) or UNKNOWN, slug(city.department) or UNKNOWN
    return [("France", FRANCE_HUB), (city.region or "Région non renseignée", region_path(rkey)),
            (city.department or "Département non renseigné", department_path(rkey, dkey)),
            (city.name, directory_city_path(city))]


def breadcrumbs(trail, current):
    parts = [f'<a href="{escape(path, quote=True)}">{escape(label)}</a>' for label, path in trail]
    parts.append(f'<span aria-current="page">{escape(current)}</span>')
    return '<nav class="directory-crumbs" aria-label="Fil d’Ariane">' + '<span aria-hidden="true">/</span>'.join(parts) + '</nav>'


def listing(items):
    return '<ul class="city-links">' + "".join(
        f'<li><a href="{escape(path, quote=True)}"><strong>{escape(label)}</strong><small>{escape(detail)}</small></a></li>'
        for path, label, detail in items
    ) + '</ul>'


def station_links(stations, preserve_order=False):
    ordered = list(stations) if preserve_order else sorted(stations, key=lambda station: (slug(station.brand_name or ""), station.id))
    return listing((station_path(station), clean(station.brand_name) if known_brand(station) else "Station-service",
                    " · ".join(filter(None, (clean(station.adresse), clean(station.cp), clean(station.ville)))))
                   for station in ordered)


def nearby_station_links(station, city, limit=8):
    # Prefer the same town, then real neighbours from the department snapshot.
    # No extra SQL or remote routing requests for these editorial links.
    local = [other for other in city.stations.values() if other.id != station.id]
    if not usable_location(station.latitude, station.longitude):
        return sorted(local, key=lambda other: other.id)[:limit]
    lat, lon = radians(station.latitude), radians(station.longitude)

    def distance(other):
        if not usable_location(other.latitude, other.longitude):
            return float("inf")
        a, b = radians(other.latitude), radians(other.longitude)
        h = sin((a-lat)/2)**2 + cos(lat)*cos(a)*sin((b-lon)/2)**2
        return 12742 * asin(sqrt(min(1, max(0, h))))

    local.sort(key=lambda other: (distance(other), other.id))
    region = catalog.geography.get(slug(city.region) or UNKNOWN, {})
    dept = region.get("departments", {}).get(slug(city.department) or UNKNOWN, {})
    adjacent = [(distance(other), other.id, other) for town in dept.get("cities", []) if town.canonical != city.canonical
                for other in town.stations.values() if other.id != station.id]
    close = [other for km, _, other in sorted(adjacent) if km <= 25]
    return (local + close)[:limit]


def breadcrumb_schema(path, trail, current):
    entries = [*trail, (current, path)]
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": label, "item": canonical_origin() + url}
        for i, (label, url) in enumerate(entries, 1)
    ]}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + '</script>'


def directory_response(title, description, body, path, trail, current, indexable=True):
    structured = breadcrumb_schema(path, trail, current)
    return render(title + " | Fuellytics", description, breadcrumbs(trail, current) + body,
                  path, indexable=indexable and indexing_enabled(), structured=structured)


def city_has_fuels(city):
    return any(city.fuels.get(fuel) for fuel in FUELS)


def directory_paths(city_map, geography):
    paths = []
    for rkey, region in geography.items():
        if rkey != UNKNOWN and any(city_has_fuels(city) for dept in region["departments"].values() for city in dept["cities"]):
            paths.append(region_path(rkey))
        for dkey, dept in region["departments"].items():
            if rkey != UNKNOWN and dkey != UNKNOWN and any(city_has_fuels(city) for city in dept["cities"]):
                paths.append(department_path(rkey, dkey))
    paths.extend(directory_city_path(city) for city in city_map.values() if city_has_fuels(city))
    return paths


def location_counts(cities):
    return f"{len(cities)} villes · {sum(len(city.stations) for city in cities)} stations"


def france_sections(geography):
    entries = []
    for rkey, region in sorted(geography.items(), key=lambda item: (item[0] == UNKNOWN, item[0])):
        towns = [city for dept in region["departments"].values() for city in dept["cities"]]
        entries.append((region_path(rkey), region["label"], location_counts(towns)))
    return ('<h2>Explorer la France par région</h2>'
            '<p>Retrouvez les villes, stations-service et carburants par région et département.</p>'
            + (listing(entries) if entries else '<p>Aucune région disponible pour le moment.</p>'))


@router.get(DIRECTORY, include_in_schema=False)
def france_directory():
    # Keep one canonical national directory: the existing city-search page.
    return RedirectResponse(FRANCE_HUB, status_code=301)


@router.get(DIRECTORY + "/region/{region}", response_class=HTMLResponse)
def region_directory(region: str = URLPath(max_length=180), db: Session = Depends(get_db)):
    catalog.read(db)
    key = slug(region)
    data = catalog.geography.get(key)
    if data is None:
        return missing_city("Cette région ne figure pas dans le répertoire.")
    path = region_path(key)
    if region != key:
        return RedirectResponse(path, status_code=301)
    title = f"Prix des carburants : {data['label']}"
    entries = [(department_path(key, dkey), dept["label"], location_counts(dept["cities"]))
               for dkey, dept in sorted(data["departments"].items())]
    cities = [city for dept in data["departments"].values() for city in dept["cities"]]
    body = f'<h1>{escape(title)}</h1><p>{escape(location_counts(cities))}. Choisissez un département pour consulter les villes et leurs stations.</p>'
    body += '<h2>Départements</h2>' + listing(entries)
    body += '<h2>Villes et stations par département</h2><ul class="directory-towns">'
    for dkey, dept in sorted(data["departments"].items()):
        body += (f'<li><h3><a href="{department_path(key, dkey)}">{escape(dept["label"])}</a></h3>'
                 + listing((directory_city_path(city), city.name, f"{len(city.stations)} stations")
                           for city in sorted(dept["cities"], key=lambda city: city.canonical)) + '</li>')
    body += '</ul>'
    return directory_response(title, f"Consultez les départements, villes et stations de {data['label']}.", body, path,
                              [("France", FRANCE_HUB)], data["label"], key != UNKNOWN and any(city_has_fuels(city) for city in cities))


@router.get(DIRECTORY + "/departement/{region}/{department}", response_class=HTMLResponse)
def department_directory(region: str = URLPath(max_length=180), department: str = URLPath(max_length=180),
                         db: Session = Depends(get_db)):
    catalog.read(db)
    rkey, dkey = slug(region), slug(department)
    parent = catalog.geography.get(rkey)
    dept = parent["departments"].get(dkey) if parent else None
    if dept is None:
        return missing_city("Ce département ne figure pas dans le répertoire.")
    path = department_path(rkey, dkey)
    if (region, department) != (rkey, dkey):
        return RedirectResponse(path, status_code=301)
    towns = sorted(dept["cities"], key=lambda city: city.canonical)
    title = f"Prix des carburants et stations : {dept['label']}"
    body = f'<h1>{escape(title)}</h1><p>{escape(location_counts(towns))}. Retrouvez tous les carburants et les stations par commune.</p>'
    body += '<h2>Villes et stations</h2><ul class="directory-towns">'
    for city in towns:
        body += (f'<li><h3><a href="{directory_city_path(city)}">{escape(city.name)}</a></h3>'
                 f'<p>{escape(", ".join(city.postcodes[:4]))} · {len(city.stations)} stations</p>'
                 + station_links(city.stations.values()) + '</li>')
    body += '</ul>'
    return directory_response(title, f"Liste des villes et stations-service de {dept['label']} ; comparez les prix et les carburants disponibles.",
                              body, path, [("France", FRANCE_HUB), (parent["label"], region_path(rkey))],
                              dept["label"], rkey != UNKNOWN and dkey != UNKNOWN and any(city_has_fuels(city) for city in towns))


@router.get(DIRECTORY + "/ville/{name}", response_class=HTMLResponse)
def city_directory(name: str = URLPath(max_length=180), db: Session = Depends(get_db)):
    by_slug, _ = catalog.read(db)
    canonical = "--".join(slug(part) for part in name.split("--"))
    city = by_slug.get(canonical)
    if city is None:
        return missing_city("Cette ville ne figure pas dans le répertoire.")
    path = directory_city_path(city)
    if name != canonical:
        return RedirectResponse(path, status_code=301)
    title = f"Stations-service et carburants à {city.name}"
    body = f'<h1>{escape(title)}</h1><p>{escape(" · ".join(filter(None, (city.department, ", ".join(city.postcodes)))))}. {len(city.stations)} stations répertoriées.</p>'
    body += '<h2>Comparer les prix par carburant</h2>'
    fuels = [(city_url(city, fuel), DISPLAY_NAMES[fuel], f"{city.fuels[fuel]} stations proposant ce carburant")
             for fuel in FUELS if city.fuels.get(fuel)]
    body += listing(fuels) if fuels else '<p>Aucun carburant déclaré pour le moment.</p>'
    body += '<h2>Toutes les stations de la ville</h2>' + station_links(city.stations.values())
    return directory_response(title, f"Retrouvez les stations-service de {city.name} et comparez les prix par carburant.",
                              body, path, city_trail(city)[:-1], city.name, city_has_fuels(city))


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
    body = (breadcrumbs(city_trail(city), DISPLAY_NAMES[code]) + f"<h1>{escape(title)}</h1><p class=\"city-department\">{escape(city.department)}</p>"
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
    body += f'<p><a class="directory-entry" href="{directory_city_path(city)}">Tous les carburants et stations à {escape(city.name)}</a></p>'
    body += '<p class="city-source">Prix et disponibilités issus des données gouvernementales.</p>'
    count_page(background,db,"city")
    return render(f"{title} – Fuellytics", description, body, canonical, indexable=bool(stations), city=city.canonical,
                  ad_markup=adsense.placement_markup(request, db, "city") if prices else "",
                  structured=breadcrumb_schema(canonical, city_trail(city), DISPLAY_NAMES[code]))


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

SITEMAP_CATEGORIES = ("pages", "villes", "stations")


def sitemap_group(db, category):
    if category == "stations":
        paths = station_sitemap_paths(db)
    elif category == "pages":
        city_map, _ = catalog.read(db)
        paths = ["/", "/overview", "/about", "/prix-carburant"]
        paths.extend(directory_paths(city_map, catalog.geography))
    elif category == "villes":
        city_map, _ = catalog.read(db)
        paths = [city_url(city, fuel) for city in city_map.values()
                 for fuel in FUELS if city.fuels.get(fuel)]
    else:
        raise HTTPException(404, "Sitemap introuvable")
    return list(dict.fromkeys(paths))


def sitemap_paths(db):
    # Historical flat inventory kept for old paged sitemap URLs.
    return list(dict.fromkeys(path for category in SITEMAP_CATEGORIES
                              for path in sitemap_group(db, category)))


def sitemap_filename(category, page=1):
    return f"/sitemap-{category}{'' if page == 1 else f'-{page}'}.xml"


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
    # Stable URL already submitted to search engines. All child sitemaps
    # are at the host root so their scope includes their public URLs.
    root = ET.Element("sitemapindex", xmlns=SITEMAP_NS)
    origin = canonical_origin()
    for category in SITEMAP_CATEGORIES:
        count = len(sitemap_group(db, category))
        for page in range(1, (count + SITEMAP_LIMIT - 1) // SITEMAP_LIMIT + 1):
            ET.SubElement(ET.SubElement(root, "sitemap"), "loc").text = origin + sitemap_filename(category, page)
    return xml_response(root)


@router.get("/sitemap-{name}.xml", include_in_schema=False)
def category_sitemap(name: str = URLPath(max_length=32), db: Session = Depends(get_db)):
    match = re.fullmatch(r"(pages|villes|stations)(?:-([1-9][0-9]{0,5}))?", name)
    if not match:
        raise HTTPException(404, "Sitemap introuvable")
    category, suffix = match.groups()
    page = int(suffix) if suffix else 1
    if suffix and page == 1:
        return RedirectResponse(sitemap_filename(category), status_code=301)
    paths = sitemap_group(db, category)
    start = (page - 1) * SITEMAP_LIMIT
    if start >= len(paths):
        raise HTTPException(404, "Sitemap introuvable")
    return sitemap_urls(paths[start:start + SITEMAP_LIMIT])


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
