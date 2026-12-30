"""Private settings and a no-store, server-verified advertising eligibility check."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
import adsense
import billing
from advertising_models import AdSenseSettings
from db import get_db
from routes.account import private, same_origin
from routes.admin import check_admin

router = APIRouter(tags=["adsense"])


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool
    publisher: str = Field(max_length=23)
    station_slot: str = Field(max_length=20)
    city_slot: str = Field(max_length=20)
    approved: bool
    cmp_ready: bool
    manual_only: bool


def state(db):
    try:
        value = adsense.settings(db)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Configuration AdSense indisponible : migration 0013 requise.") from None
    return dict(settings=value, environment_ready=adsense.permitted_environment(),
                ready=adsense.permitted_environment() and adsense.ready(value))


@router.get("/api/admin/adsense")
def read(response: Response, db: Session = Depends(get_db), _=Depends(check_admin)):
    private(response)
    return state(db)


@router.put("/api/admin/adsense")
def write(data: SettingsInput, request: Request, response: Response,
          db: Session = Depends(get_db), _=Depends(check_admin)):
    same_origin(request)
    private(response)
    values = data.model_dump()
    if not adsense.valid(values) or (data.enabled and not adsense.ready(values)):
        raise HTTPException(422, "Identifiants ou prérequis invalides : vérifiez les blocs, l'approbation et le consentement.")
    values["updated_at"] = datetime.now(timezone.utc)
    try:
        insert = billing.insert_for(db, AdSenseSettings).values(id=1, **values)
        db.execute(insert.on_conflict_do_update(index_elements=["id"], set_=values))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Enregistrement AdSense indisponible.") from None
    db.expire_all()
    return state(db)


@router.get("/ads/adsense/{placement}")
def public_status(placement: str, request: Request, response: Response, db: Session = Depends(get_db)):
    private(response)
    return {"configuration": adsense.eligible(request, db, placement)}
