import os
import json
import logging
import tempfile
from fastapi import APIRouter, Query, Response, HTTPException
from typing import Literal
from statistics import median
from fuel_data import FUELS, utc
from models import Station, Prix, StationFuelCurrent
from datetime import datetime, timedelta, timezone
from fastapi.responses import JSONResponse
from collections import defaultdict
from db import SessionLocal

router = APIRouter()


DATA_DIR = "static/recap"
log = logging.getLogger("fuellytics.recap")


def publish_recap(path, data):
    # Readers keep the previous complete JSON until the new file is published.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(path),
                                         prefix=".recap-", suffix=".tmp", delete=False) as stream:
            temporary = stream.name
            json.dump(data, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)

def calculate_zones():
    log.info("Rebuilding recap from committed fuel data")
    db : SessionLocal = SessionLocal()
    try:
        os.makedirs(DATA_DIR, exist_ok=True)

        fuels = ['SP95', 'SP98', 'E10', 'E85', 'GAZOLE', 'GPLC']
        today = datetime.now(timezone.utc).date()
        old_price_cutoff = datetime.now(timezone.utc) - timedelta(seconds=int(os.getenv("PRICE_STALE_SECONDS", "604800")))
        days = [today - timedelta(days=i) for i in reversed(range(7))]

        for fuel in fuels:
            recap = defaultdict(lambda: {
                "station_count": 0,
                "cheapest_ville": None,
                "avg_price": [],
                "min_price": [],
                "max_price": [],
                "date": [],
                "history": {}
            })

            stations = db.query(Station).all()
            stations_by_id = {s.id: s for s in stations}

            prices = db.query(Prix).filter(Prix.carburant == fuel).all()

            prices_by_day = defaultdict(list)
            for price in prices:
                if price.date_maj:
                    day = price.date_maj.date()
                    if day in days:
                        prices_by_day[day].append(price)

            # Immutable upstream history is not a daily snapshot. Today's recap
            # must include all currently available prices, including older updates.
            from types import SimpleNamespace
            current = db.query(StationFuelCurrent).filter(
                StationFuelCurrent.fuel_type == fuel,
                StationFuelCurrent.is_available.is_(True),
                StationFuelCurrent.price.is_not(None),
            ).all()
            prices_by_day[today] = [SimpleNamespace(station_id=p.station_id, valeur=p.price) for p in current]

            # Separate current aggregates by zone type: region and department
            # names can coincide (e.g. Guadeloupe), unlike the legacy recap keys.
            groups = {"region": defaultdict(list), "departement": defaultdict(list)}
            for price in current:
                station = stations_by_id.get(price.station_id)
                if station:
                    for level, name in (("region", station.region), ("departement", station.departement)):
                        if name:
                            groups[level][name].append(price)
            def current_stats(rows):
                values = [row.price for row in rows]
                return {"station_count": len(values), "avg_price": round(sum(values)/len(values), 3),
                        "min_price": min(values), "max_price": max(values), "median_price": median(values),
                        "outdated_price_count": sum(row.price_updated_at is None or utc(row.price_updated_at) < old_price_cutoff
                            for row in rows)} if values else {}
            map_zones = {level: {name: current_stats(values) for name, values in zones.items()} for level, zones in groups.items()}
            map_zones["france"] = current_stats(current)
            recap["map_zones"] = map_zones
            recap["_meta"] = {"calculated_at": datetime.now(timezone.utc).isoformat(),
                              "source_seen_at": max((utc(price.source_seen_at) for price in current), default=None)}
            if recap["_meta"]["source_seen_at"]:
                recap["_meta"]["source_seen_at"] = recap["_meta"]["source_seen_at"].isoformat()

            all_region_keys = set()
            all_departement_keys = set()

            for day in days:
                day_prices = prices_by_day.get(day, [])

                all_prices = []
                min_station = None
                max_station = None

                regions = defaultdict(list)
                departements = defaultdict(list)

                for p in day_prices:
                    station = stations_by_id.get(p.station_id)
                    if not station:
                        continue

                    info = {
                        "station": station,
                        "prix": p.valeur
                    }

                    all_prices.append(info)
                    regions[station.region].append(info)
                    departements[station.departement].append(info)

                def update_zone(zone_name, group):
                    prices = [g["prix"] for g in group]
                    if not prices:
                        return

                    recap[zone_name]["station_count"] = len(set(g["station"].id for g in group))
                    min_info = min(group, key=lambda g: g["prix"])
                    max_info = max(group, key=lambda g: g["prix"])

                    if day == today:
                        recap[zone_name]["cheapest_ville"] = min_info["station"].ville

                    recap[zone_name]["avg_price"].append(round(sum(prices) / len(prices), 3))
                    recap[zone_name]["min_price"].append(round(min(prices), 3))
                    recap[zone_name]["max_price"].append(round(max(prices), 3))
                    recap[zone_name]["date"].append(str(day))

                    recap[zone_name]["history"][str(day)] = {
                        "min": {
                            "adresse": min_info["station"].adresse,
                            "ville": min_info["station"].ville,
                            "prix": min_info["prix"],
                            "services": min_info["station"].services
                        },
                        "max": {
                            "adresse": max_info["station"].adresse,
                            "ville": max_info["station"].ville,
                            "prix": max_info["prix"],
                            "services": max_info["station"].services
                        }
                    }

                update_zone("france", all_prices)

                for region, infos in regions.items():
                    if region:
                        update_zone(region, infos)
                        all_region_keys.add(region)

                for dept, infos in departements.items():
                    if dept:
                        update_zone(dept, infos)
                        all_departement_keys.add(dept)

            avg_region_price = []
            avg_departement_price = []

            for region in all_region_keys:
                if recap[region]["avg_price"]:
                    avg = recap[region]["avg_price"][-1]
                    avg_region_price.append({"nom": region, "valeur": avg})

            for dept in all_departement_keys:
                if recap[dept]["avg_price"]:
                    avg = recap[dept]["avg_price"][-1]
                    avg_departement_price.append({"nom": dept, "valeur": avg})

            # Ajout au recap
            recap["avg_region_price"] = avg_region_price
            recap["avg_departement_price"] = avg_departement_price

            output_path = os.path.join(DATA_DIR, f"{fuel}.json")
            publish_recap(output_path, recap)
        log.info("Recap published for all fuels")
    except Exception as e:
        log.exception("Recap rebuild failed; committed fuel data remains available")
        raise

    finally:
        db.close()



@router.get("/recap")
async def get_recap(
    zone: str = Query(default="france"),
    fuel: str = Query(default="SP95")
):
    file_path = os.path.join(DATA_DIR, f"{fuel.upper()}.json")

    if not os.path.exists(file_path):
        return JSONResponse(status_code=404, content={"error": "Fuel type not found"})

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    zone_data = data.get(zone)
    if not zone_data:
        return JSONResponse(status_code=404, content={"error": "Zone not found"})

    response = {
        "station_count": zone_data.get("station_count"),
        "cheapest_ville": zone_data.get("cheapest_ville"),
        "avg_price": zone_data.get("avg_price"),
        "min_price": zone_data.get("min_price"),
        "max_price": zone_data.get("max_price"),
        "date": zone_data.get("date"),
        "history": zone_data.get("history")
    }

    return response


@router.get("/map/zones")
def map_zones(response: Response, zone_type: Literal["region", "departement"] = "region", fuel: str = Query("E10", min_length=2, max_length=8)):
    from map_stats import aggregate_response
    fuel = fuel.upper()
    if fuel not in FUELS:
        raise HTTPException(422, "Unsupported fuel")
    result = aggregate_response(fuel, zone_type)
    if result is None:
        raise HTTPException(503, "Statistiques indisponibles")
    response.headers["Cache-Control"] = "public, max-age=30"
    return result

@router.get("/recap/price")
async def get_recap_price(
    zone_type: str = Query(default="region"),
    fuel: str = Query(default="SP95")
) :
    file_path = os.path.join(DATA_DIR, f"{fuel.upper()}.json")

    if not os.path.exists(file_path):
        return JSONResponse(status_code=404, content={"error": "Fuel type not found"})

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if zone_type != "region" and zone_type != "departement":
        return JSONResponse(status_code=404, content={"error": "Zone type not found"})

    response = data.get(f"avg_{zone_type}_price")

    return response
