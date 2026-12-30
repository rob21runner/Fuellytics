"""Admin-managed contextual ads. All writes are protected by admin identity and Origin."""
import base64
import binascii
import os
import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

import billing
from advertising import campaign, valid_local_image, valid_target
from advertising_models import AdCampaign
from db import get_db
from models import Interaction
from fuel_data import utc
from monetization import DEVICE_COOKIE, campaign as environment_campaign
from product_metrics import PARIS, period_bounds
from routes.account import same_origin, private
from routes.admin import check_admin

router = APIRouter(tags=["advertising"])
MAX_IMAGE = 350_000
MAX_BODY = 500_000


class CampaignInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool
    title: str = Field(max_length=100)
    text: str = Field(max_length=180)
    url: str = Field(max_length=2048)
    image_action: str = Field(pattern=r"^(keep|remove|upload|local)$")
    image_path: str = Field(default="", max_length=512)
    image_base64: str = Field(default="", max_length=MAX_BODY)


def png_bytes(value):
    """Only permit bounded, browser-generated RGB(A) PNGs; no active SVG or metadata."""
    try:
        raw = base64.b64decode(value, validate=True)
        if not 45 <= len(raw) <= MAX_IMAGE or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError()
        offset = 8
        seen_header = seen_data = seen_end = False
        compressed = bytearray()
        while offset < len(raw):
            if offset + 12 > len(raw):
                raise ValueError()
            size = int.from_bytes(raw[offset:offset+4], "big")
            stop = offset + size + 12
            if stop > len(raw):
                raise ValueError()
            kind = raw[offset+4:offset+8]
            data = raw[offset+8:stop-4]
            if zlib.crc32(kind + data) != int.from_bytes(raw[stop-4:stop], "big"):
                raise ValueError()
            if kind == b"IHDR":
                if seen_header or offset != 8 or size != 13:
                    raise ValueError()
                width, height, depth, colour, compression, filtering, interlace = struct.unpack(">IIBBBBB", data)
                if not (1 <= width <= 700 and 1 <= height <= 400 and depth == 8 and colour in (2, 6)
                        and compression == filtering == interlace == 0):
                    raise ValueError()
                seen_header = True
            elif kind == b"IDAT":
                if not seen_header or seen_end:
                    raise ValueError()
                seen_data = True
                compressed.extend(data)
            elif kind == b"IEND":
                if not seen_data or size != 0 or stop != len(raw):
                    raise ValueError()
                seen_end = True
            elif kind not in (b"sRGB", b"gAMA", b"cHRM", b"pHYs") or not seen_header or seen_data or size > 32:
                raise ValueError()
            offset = stop
        if not seen_end:
            raise ValueError()
        stride = width * (3 if colour == 2 else 4) + 1
        expected = stride * height
        inflater = zlib.decompressobj()
        pixels = inflater.decompress(bytes(compressed), expected + 1)
        if len(pixels) != expected or not inflater.eof or inflater.unused_data or any(n > 4 for n in pixels[::stride]):
            raise ValueError()
        return raw
    except (ValueError, binascii.Error, struct.error, zlib.error):
        raise HTTPException(422, "Image PNG invalide ou trop volumineuse (350 Ko maximum).") from None


async def input_body(request: Request):
    same_origin(request)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Envoyez un objet JSON.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Demande trop volumineuse.")
        raw.extend(chunk)
    try:
        value = CampaignInput.model_validate_json(bytes(raw))
    except ValidationError:
        raise HTTPException(422, "Vérifiez les champs de la campagne.") from None
    if any(ord(c) < 32 or ord(c) == 127 for c in value.title + value.text):
        raise HTTPException(422, "Les champs ne doivent pas contenir de caractères de contrôle.")
    if (value.enabled and not value.title.strip()) or ((value.enabled or value.url) and not valid_target(value.url)):
        raise HTTPException(422, "Indiquez un titre et une adresse HTTPS valides pour activer la campagne.")
    if value.image_action == "local":
        if not value.image_path or not valid_local_image(value.image_path):
            raise HTTPException(422, "Utilisez une image locale sous /static/ads/.")
        path = Path(value.image_path[1:]).resolve()
        if not path.is_relative_to(Path("static/ads").resolve()) or not path.is_file():
            raise HTTPException(422, "Ce fichier local est introuvable.")
    if value.image_action == "upload" and not value.image_base64:
        raise HTTPException(422, "Sélectionnez une image.")
    return value


def state(db):
    try:
        row = db.get(AdCampaign, 1)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, 'Configuration publicitaire indisponible. Vérifiez la migration 0009.') from None
    fallback = environment_campaign()
    env_active = bool(fallback)
    if row is None:
        return dict(source="environment", enabled=env_active, title=os.getenv("AD_TITLE", "").strip()[:100],
                    text=os.getenv("AD_TEXT", "").strip()[:180], url=os.getenv("AD_URL", "")[:2048],
                    image_path=os.getenv("AD_IMAGE", "")[:512], image_preview=(fallback or {}).get("image"),
                    uploaded=False, updated_at=None, environment_active=env_active)
    return dict(source="dashboard", enabled=row.enabled, title=row.title, text=row.body, url=row.url,
                image_path=row.local_image or "", image_preview="/api/admin/advertising/creative/" + row.image_key if row.image_key else row.local_image,
                uploaded=bool(row.image_key), updated_at=utc(row.updated_at).isoformat(), environment_active=env_active)


def history(db):
    last = datetime.now(PARIS).date()
    start, end = period_bounds(last - timedelta(days=29), last)
    # Group projected columns, not two separately bound JSON expressions.
    # PostgreSQL treats the JSON-key placeholders in SELECT and GROUP BY
    # as different expressions even when their bound values are identical.
    observed = select(Interaction.type.label("event_type"),
                      Interaction.data["placement"].as_string().label("placement")).where(
        Interaction.type.in_(("adImpression", "adClick")),
        Interaction.timestamp >= start.replace(tzinfo=None),
        Interaction.timestamp < end.replace(tzinfo=None)).subquery()
    events = db.execute(select(observed.c.event_type, observed.c.placement, func.count()).group_by(
        observed.c.event_type, observed.c.placement)).all()
    counts = {(kind, place): n for kind, place, n in events}
    return dict(from_date=(last-timedelta(days=29)).isoformat(), to_date=last.isoformat(),
                impressions={p: counts.get(("adImpression", p), 0) for p in ("splash", "station")},
                clicks={p: counts.get(("adClick", p), 0) for p in ("splash", "station")})


@router.get("/admin/advertising", response_class=HTMLResponse)
def page(response: Response, _=Depends(check_admin)):
    private(response)
    with open("templates/admin-advertising.html", encoding="utf-8") as file:
        return file.read()


@router.get("/api/admin/advertising")
def read(response: Response, db: Session = Depends(get_db), _=Depends(check_admin)):
    private(response)
    return dict(campaign=state(db), metrics=history(db))


@router.put("/api/admin/advertising")
async def write(request: Request, response: Response, _=Depends(check_admin), db: Session = Depends(get_db)):
    data = await input_body(request)
    try:
        current = db.get(AdCampaign, 1)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, 'Configuration publicitaire indisponible. Vérifiez la migration 0009.') from None
    if data.image_action == "keep":
        if current:
            image_key, image_data, local_image = current.image_key, current.image_data, current.local_image
        else:
            image_key, image_data = None, None
            local_image = os.getenv("AD_IMAGE", "").strip()
            if not valid_local_image(local_image):
                local_image = None
    elif data.image_action == "upload":
        image_key, image_data, local_image = str(uuid4()), png_bytes(data.image_base64), None
    elif data.image_action == "local":
        image_key, image_data, local_image = None, None, data.image_path or None
    else:
        image_key, image_data, local_image = None, None, None
    values = dict(enabled=data.enabled, title=data.title.strip(), body=data.text.strip(), url=data.url,
                  local_image=local_image or None, image_key=image_key, image_data=image_data,
                  updated_at=datetime.now(timezone.utc))
    insert = billing.insert_for(db, AdCampaign).values(id=1, **values)
    try:
        db.execute(insert.on_conflict_do_update(index_elements=["id"], set_=values))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, 'Enregistrement momentanément indisponible.') from None
    db.expire_all()
    private(response)
    return dict(campaign=state(db), metrics=history(db))


@router.delete("/api/admin/advertising")
def reset(request: Request, response: Response, db: Session = Depends(get_db), _=Depends(check_admin)):
    same_origin(request)
    try:
        db.execute(delete(AdCampaign).where(AdCampaign.id == 1))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Configuration publicitaire indisponible.") from None
    private(response)
    return dict(campaign=state(db), metrics=history(db))


def creative_response(db, key, *, public):
    row = db.get(AdCampaign, 1)
    if not row or row.image_key != str(key) or not row.image_data or (public and not row.enabled):
        raise HTTPException(404, "Image introuvable.")
    response = Response(row.image_data, media_type="image/png",
                        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"})
    private(response)
    return response


@router.get("/api/admin/advertising/creative/{key}")
def admin_image(key: UUID, db: Session = Depends(get_db), _=Depends(check_admin)):
    return creative_response(db, key, public=False)


@router.get("/ads/creative/{key}")
def public_image(key: UUID, request: Request, db: Session = Depends(get_db)):
    who = billing.identity(db, request.cookies.get(DEVICE_COOKIE))
    if who and who["ad_free"]:
        raise HTTPException(404, "Image introuvable.")
    return creative_response(db, key, public=True)
