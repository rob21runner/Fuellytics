"""Anonymous station reports and authenticated moderation."""
from collections import OrderedDict, deque
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, UUID4, ValidationError, model_validator
from sqlalchemy import and_, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from billing import insert_for
from db import get_db, lock_station_writes
from enrich_stations import distance
from public_pages import map_config
from fuel_data import FUELS, fuel_status, utc
from models import Station, StationFuelCurrent, StationReport
from routes.account import same_origin
from routes.admin import check_moderator, configured_admin

router = APIRouter(tags=["station reports"])
MAX_BODY = 4096
MAX_PAGE = 30
_buckets = OrderedDict()
_lock = Lock()

ReportState = Literal["pending", "verified", "dismissed"]


class StationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: UUID4
    kind: Literal["price", "rupture", "brand", "location"]
    fuel: str | None = Field(default=None, max_length=8)
    price_mills: StrictInt | None = Field(default=None, ge=1, le=9999)
    details: str = Field(default="", max_length=280)
    proposed_latitude: float | None = Field(default=None, ge=-90, le=90, strict=True, allow_inf_nan=False)
    proposed_longitude: float | None = Field(default=None, ge=-180, le=180, strict=True, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_for_kind(self):
        fuel_report = self.kind in ("price", "rupture")
        if fuel_report and self.fuel not in FUELS:
            raise ValueError("Carburant inconnu")
        coordinates = self.proposed_latitude is not None and self.proposed_longitude is not None
        if (self.proposed_latitude is None) != (self.proposed_longitude is None) or coordinates and self.kind != "location":
            raise ValueError("Position proposée invalide")
        if not fuel_report and (self.fuel is not None or not self.details and not coordinates):
            raise ValueError("Précisez l’enseigne ou l’emplacement proposé")
        if (self.kind == "price") != (self.price_mills is not None):
            raise ValueError("Prix proposé invalide")
        if any(ord(char) < 32 and char not in "\r\n\t" for char in self.details):
            raise ValueError("Commentaire invalide")
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["verified", "dismissed"]
    apply_location: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def valid_decision(self):
        if self.apply_location and self.state != "verified":
            raise ValueError("Décision incompatible")
        return self


async def parse_body(request, model):
    same_origin(request)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Format de demande invalide.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Signalement trop long.")
        body.extend(chunk)
    try:
        return model.model_validate(json.loads(body))
    except (ValueError, ValidationError, RecursionError):
        raise HTTPException(422, "Vérifiez les informations saisies.") from None


async def submission_body(request: Request):
    return await parse_body(request, StationSubmission)


async def decision_body(request: Request):
    return await parse_body(request, Decision)


def rate_limit(request):
    """Keep a bounded rolling limit in worker memory without storing IPs in the database."""
    host = request.client.host if request.client else "unknown"
    now = monotonic()
    with _lock:
        bucket = _buckets.setdefault(host, deque())
        while bucket and now - bucket[0] >= 600:
            bucket.popleft()
        if len(bucket) >= 5:
            wait = max(1, int(600 - (now - bucket[0])) + 1)
            raise HTTPException(429, "Trop de signalements. Réessayez dans quelques minutes.",
                                headers={"Retry-After": str(wait)})
        bucket.append(now)
        _buckets.move_to_end(host)
        while len(_buckets) > 1024:
            _buckets.popitem(last=False)


@router.post("/stations/{station_id}/reports", status_code=201)
def submit(station_id: int, request: Request, response: Response,
           report: StationSubmission = Depends(submission_body), db: Session = Depends(get_db)):
    rate_limit(request)
    if not 0 < station_id <= 9223372036854775807:
        raise HTTPException(404, "Station introuvable.")
    values = dict(id=str(report.id), station_id=station_id, kind=report.kind, fuel_type=report.fuel,
                  reported_price_mills=report.price_mills, details=report.details,
                  proposed_latitude=report.proposed_latitude, proposed_longitude=report.proposed_longitude)
    try:
        existing = db.get(StationReport, values["id"])
        if existing is not None:
            if any(getattr(existing, field) != value for field, value in values.items()):
                raise HTTPException(409, "Cette demande a déjà été utilisée.")
            response.status_code = 200
            return {"received": True}
        station = db.get(Station, station_id)
        if station is None:
            raise HTTPException(404, "Station introuvable.")
        snapshot = {}
        if report.proposed_latitude is not None:
            if station.latitude is None or station.longitude is None:
                raise HTTPException(422, "La station ne possède pas de position de référence.")
            shift = distance(station.latitude, station.longitude, report.proposed_latitude, report.proposed_longitude)
            if not 1 <= shift <= 5000:
                raise HTTPException(422, "Déplacez le repère entre 1 m et 5 km de la position actuelle.")
            snapshot = dict(original_latitude=station.latitude, original_longitude=station.longitude,
                            original_location_source=station.location_source)
        statement = insert_for(db, StationReport).values(**values, **snapshot, created_at=datetime.now(timezone.utc))
        inserted = db.scalar(statement.on_conflict_do_nothing(index_elements=["id"]).returning(StationReport.id))
        if inserted is None:
            existing = db.get(StationReport, values["id"])
            if existing is None or any(getattr(existing, field) != value for field, value in values.items()):
                raise HTTPException(409, "Cette demande a déjà été utilisée.")
            response.status_code = 200
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Enregistrement momentanément indisponible.") from None
    return {"received": True}


@router.get("/admin/reports", response_class=HTMLResponse)
def moderation_page(_reviewer: str = Depends(check_moderator)):
    path = Path(__file__).resolve().parents[1] / "templates" / "station-reports.html"
    page = path.read_text(encoding="utf-8").replace("<!-- PUBLIC_MAP_CONFIG -->", map_config())
    if configured_admin(_reviewer):
        return page.replace("<!-- MODERATOR_DASHBOARD_LINK -->", '<a class="back-map" href="/admin">Tableau de bord</a>')
    return page.replace("<!-- MODERATOR_DASHBOARD_LINK -->", "")


@router.get("/api/admin/reports")
def moderation_list(state: ReportState = "pending", offset: int = Query(0, ge=0, le=100000),
                    kind: Literal["price", "rupture", "brand", "location"] | None = None,
                    _reviewer: str = Depends(check_moderator), db: Session = Depends(get_db)):
    report, current = StationReport, StationFuelCurrent
    order = (report.created_at, report.id) if state == "pending" else (report.reviewed_at.desc(), report.id)
    statement = select(report, Station, current).join(Station, Station.id == report.station_id).outerjoin(
        current, and_(current.station_id == report.station_id, current.fuel_type == report.fuel_type)
    ).where(report.state == state)
    counts_query = select(report.state, func.count()).group_by(report.state)
    if kind:
        statement = statement.where(report.kind == kind)
        counts_query = counts_query.where(report.kind == kind)
    counts = dict(db.execute(counts_query).all())
    rows = db.execute(statement.order_by(*order).offset(offset).limit(MAX_PAGE + 1)).all()
    result = []
    for item, station, fuel in rows[:MAX_PAGE]:
        result.append({
            "id": item.id, "station_id": item.station_id, "kind": item.kind, "fuel": item.fuel_type,
            "price_mills": item.reported_price_mills, "details": item.details, "state": item.state,
            "created_at": utc(item.created_at), "reviewed_at": utc(item.reviewed_at), "reviewed_by": item.reviewed_by,
            "station": {"brand": station.brand_name, "address": station.adresse, "city": station.ville,
                        "lat": station.latitude, "lon": station.longitude},
            "official_fuel": fuel_status(fuel) if fuel else None,
            "proposed_location": ({"lat": item.proposed_latitude, "lon": item.proposed_longitude}
                                  if item.proposed_latitude is not None else None),
            "original_location": ({"lat": item.original_latitude, "lon": item.original_longitude,
                                   "source": item.original_location_source}
                                  if item.original_latitude is not None else None),
            "official_location": {"lat": station.official_latitude, "lon": station.official_longitude},
            "location_applied_at": utc(item.location_applied_at),
            "location_changed": item.proposed_latitude is not None and (
                station.latitude != item.original_latitude or station.longitude != item.original_longitude),
        })
    return {"reports": result, "next_offset": offset + MAX_PAGE if len(rows) > MAX_PAGE else None,
            "counts": {key: counts.get(key, 0) for key in ("pending", "verified", "dismissed")}}


@router.post("/api/admin/reports/{report_id}/decision")
def resolve(report_id: UUID, reviewer: str = Depends(check_moderator), decision: Decision = Depends(decision_body),
            db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    if decision.apply_location:
        lock_station_writes(db.connection())
    item = db.scalar(select(StationReport).where(StationReport.id == str(report_id)).with_for_update())
    if item is None:
        raise HTTPException(404, "Signalement introuvable.")
    if item.state != "pending":
        if item.state != decision.state or (item.location_applied_at is not None) != decision.apply_location:
            raise HTTPException(409, "Ce signalement a déjà été traité.")
        return {"state": decision.state}
    has_position = item.kind == "location" and item.proposed_latitude is not None
    if decision.apply_location and not has_position:
        raise HTTPException(422, "Ce signalement ne contient pas de coordonnées à appliquer.")
    if has_position and decision.state == "verified" and not decision.apply_location:
        raise HTTPException(422, "Confirmez explicitement la correction cartographique.")
    if decision.apply_location:
        station = db.scalar(select(Station).where(Station.id == item.station_id).with_for_update())
        if station is None:
            raise HTTPException(404, "Station introuvable.")
        if (station.latitude, station.longitude) != (item.original_latitude, item.original_longitude):
            raise HTTPException(409, "La position a changé depuis le signalement. Vérifiez la nouvelle position avant de classer.")
    updated = db.scalar(update(StationReport).where(
        StationReport.id == str(report_id), StationReport.state == "pending"
    ).values(state=decision.state, reviewed_at=now, reviewed_by=reviewer[:128],
             location_applied_at=now if decision.apply_location else None).returning(StationReport.id))
    if updated is None:
        existing = db.get(StationReport, str(report_id))
        if existing is None:
            raise HTTPException(404, "Signalement introuvable.")
        if existing.state != decision.state or (existing.location_applied_at is not None) != decision.apply_location:
            raise HTTPException(409, "Ce signalement a déjà été traité.")
    elif decision.apply_location:
        # Keep the government source immutable; this provenance is not overwritten
        # by either price ingestion or automatic OSM enrichment.
        db.execute(update(Station).where(Station.id == item.station_id).values(
            latitude=item.proposed_latitude, longitude=item.proposed_longitude,
            location_source="manual:community:" + item.id, location_confidence=1.0, updated_at=now))
    db.commit()
    return {"state": decision.state}
