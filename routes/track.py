from fastapi import Request, APIRouter, Depends, Response, HTTPException
import json
from uuid import UUID
import re
from sqlalchemy.orm import Session

from db import get_db
from models import Interaction
from monetization import analytics_allowed
from fuel_data import FUELS

LEGACY_EVENTS = {"new_user", "pageview", "leave", "fuelChange", "stationClick", "search", "geolocUsed", "geolocDenied"}
PRODUCT_EVENTS = {"stationOpen", "navigationLaunch", "comparisonStart", "comparisonResult",
                  "citySearch", "adImpression", "adClick", "checkoutStart"}
PAGES = {"map", "overview", "/", "/overview", "about", "/about", "/admin", "city", "/account"}

router = APIRouter(prefix="/track", tags=["track"])

@router.post("/")
async def track_event(request: Request, db: Session = Depends(get_db)):
    if not analytics_allowed(request):
        return Response(status_code=204)
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 8192:
            raise HTTPException(413, 'Événement trop volumineux.')
        raw.extend(chunk)
    try:
        payload=json.loads(raw)
        uid=str(UUID(payload.get('userId','')))
        kind=payload.get('type')
        if kind not in LEGACY_EVENTS | PRODUCT_EVENTS:raise ValueError()
        page=payload.get('page','')
        if page not in PAGES:raise ValueError()
        values=payload.get('data') or {}
        if not isinstance(values,dict):raise ValueError()
        # Retain only product counters; never arbitrary GPS/search/email payloads.
        data = product_data(kind, values, db) if kind in PRODUCT_EVENTS else legacy_data(values)
    except (ValueError,TypeError,AttributeError,RecursionError):raise HTTPException(422,'Événement invalide.') from None
    interaction = Interaction(
        user_id=uid,
        type=kind,
        page=page,
        data=data,
    )
    db.add(interaction)
    db.commit()
    return {"ok": True}


def legacy_data(values):
    data = {}
    for key in ("stationId", "durationMs"):
        value = values.get(key)
        if type(value) is int and 0 <= value < 10**12:
            data[key] = value
    for key in ("fuel", "carburant"):
        if values.get(key) in FUELS:
            data[key] = values[key]
    return data


def product_data(kind, values, db):
    if kind in {"stationOpen", "navigationLaunch"}:
        view_id = UUID(values["viewId"]) if "viewId" in values else None
        if view_id is None or view_id.version != 4:
            raise ValueError()
        data = {"viewId": str(view_id)}
        if kind == "stationOpen":
            fuel = values.get("fuel")
            if fuel not in FUELS:
                raise ValueError()
            data["fuel"] = fuel
        return data
    if kind == "comparisonStart":
        return {}
    if kind == "comparisonResult":
        result = values.get("result")
        if result not in ("road", "straight_line", "unavailable", "error"):
            raise ValueError()
        return {"result": result}
    if kind == "citySearch":
        from routes.cities import catalog
        city = values.get("city")
        if not isinstance(city, str) or not re.fullmatch(r"[a-z0-9-]{1,180}", city) or city not in catalog.read(db)[0]:
            raise ValueError()
        return {"city": city}
    if kind in ("adImpression", "adClick"):
        placement = values.get("placement")
        if placement not in ("splash", "station"):
            raise ValueError()
        return {"placement": placement}
    mode = values.get("mode")
    if mode not in ("test", "live"):
        raise ValueError()
    return {"mode": mode}
