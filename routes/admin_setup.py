"""Read-only activation checklist and exact-reference purchase support."""
from datetime import timedelta
import json
import os
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import billing
from db import get_db
from models import UserAccount, Entitlement, Device, Purchase, Interaction, PaymentEvent
from monetization import settings, mail_ready, public_url
from routes.account import private
from routes.admin import check_admin

router = APIRouter(prefix="/api/admin/setup", tags=["admin"])


def legacy_summary():
    path = os.getenv("LEGACY_ANALYTICS_SUMMARY_FILE") or ".private/legacy-audience-summary.json"
    try:
        file = Path(path)
        if file.stat().st_size > 32768:
            return None
        data = json.loads(file.read_text(encoding="utf-8"))
        keys = ("events", "visitors", "pageviews", "station_clicks")
        if data.get("schema") != 1 or any(type(data.get(k)) is not int or data[k] < 0 for k in keys):
            return None
        from datetime import date
        first = date.fromisoformat(data["first_day"]).isoformat()
        last = date.fromisoformat(data["last_day"]).isoformat()
        return {**{k: data[k] for k in keys}, "first_day": first, "last_day": last}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


@router.get("")
def setup(response: Response, db: Session = Depends(get_db), _=Depends(check_admin)):
    private(response)
    cfg = settings()
    key = os.getenv("STRIPE_SECRET_KEY", "")
    expected = "sk_live_" if cfg["livemode"] else "sk_test_"
    counts = dict(db.execute(select(Purchase.status, func.count()).where(
        Purchase.livemode.is_(cfg["livemode"])).group_by(Purchase.status)).all())
    total, first, last = db.execute(select(func.count(Interaction.id), func.min(Interaction.timestamp),
                                          func.max(Interaction.timestamp))).one()
    active = db.scalar(select(func.count(Entitlement.id)).where(
        Entitlement.livemode.is_(cfg["livemode"]), Entitlement.type == "ad_free", Entitlement.status == "active"))
    devices = db.scalar(select(func.count(Device.id)).where(
        Device.livemode.is_(cfg["livemode"]), Device.revoked_at.is_(None),
        Device.last_seen_at >= billing.now() - timedelta(days=365)))
    processed = db.scalar(select(func.max(PaymentEvent.processed_at)))
    return {
        "payment_mode": cfg["mode"], "checkout_ready": cfg["ready"], "recovery_ready": mail_ready(),
        "public_url": public_url(), "webhook_url": public_url() + "/billing/webhook",
        "checks": {"app_secret": len(os.getenv("APP_SECRET", "")) >= 32,
                   "stripe_key": key.startswith(expected),
                   "webhook_secret": os.getenv("STRIPE_WEBHOOK_SECRET", "").startswith("whsec_"),
                   "smtp": mail_ready(), "https": public_url().startswith("https://"),
                   "live_enabled": os.getenv("LIVE_PAYMENTS_ENABLED") == "true"},
        "purchases": {"paid": counts.get("paid", 0), "refunded": counts.get("refunded", 0),
                      "pending": counts.get("pending", 0), "active": active, "devices": devices,
                      "gross_active_cents": counts.get("paid", 0) * 200,
                      "last_event": processed.isoformat() if processed else None},
        "audience": {"events": total, "first": first.isoformat() if first else None,
                     "last": last.isoformat() if last else None, "legacy": legacy_summary()}
    }


@router.get("/customer/{reference}")
def customer(reference: UUID, response: Response, db: Session = Depends(get_db), _=Depends(check_admin)):
    """Support reference is not an authentication credential; only admins can look it up."""
    private(response)
    user = db.get(UserAccount, str(reference))
    if not user:
        raise HTTPException(404, "Référence introuvable.")
    cfg = settings()
    entitlement = billing.entitlement(db, user.id)
    purchases = db.execute(select(Purchase.id, Purchase.status, Purchase.paid_at).where(
        Purchase.user_id == user.id, Purchase.livemode.is_(cfg["livemode"]))
        .order_by(Purchase.created_at.desc()).limit(20)).all()
    if not entitlement and not purchases:
        raise HTTPException(404, "Aucun achat dans ce mode.")
    name, domain = user.email.rsplit("@", 1)
    return {"reference": user.id, "email_hint": name[:1] + "•••@" + domain,
            "ad_free": bool(entitlement and entitlement.status == "active"),
            "devices": len(billing.active_devices(db, user.id)), "purchase_mode": cfg["mode"],
            "purchases": [{"reference": ident, "status": state,
                           "paid_at": paid.isoformat() if paid else None} for ident, state, paid in purchases]}
