from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from audience_counts import summarize
from db import get_db
from routes.account import private
from routes.admin import admin_period, check_admin

router = APIRouter(tags=["admin"])


@router.get("/api/admin/page-deliveries")
def deliveries(response: Response, first: date = Query(..., alias="from"), last: date = Query(..., alias="to"),
               db: Session = Depends(get_db), _=Depends(check_admin)):
    private(response)
    admin_period(first,last)
    try:
        return summarize(db, first, last)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503,"Comptage des pages indisponible. Vérifiez la migration 0011.") from None
