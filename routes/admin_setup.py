"""Read-only activation checklist and exact-reference purchase support."""
from datetime import timedelta
import json
import os
from pathlib import Path
from uuid import UUID
from urllib.parse import urlsplit
import secrets
from pydantic import BaseModel, ConfigDict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, Request
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

import billing
from db import get_db
from models import UserAccount, Entitlement, Device, Purchase, Interaction, PaymentEvent, SupportTicket, ComplimentaryProfile
from monetization import settings, public_url, mail_ready, stripe_key_matches_mode, purchase_offer_enabled
from routes.account import private, same_origin
from routes.admin import check_admin

router = APIRouter(prefix="/api/admin/setup", tags=["admin"])


def ticket_origin(request: Request):
    """Allow the canonical origin or the exact configured HTTPS admin alias.
    Never accept null, arbitrary hosts, or an alias Origin on another host.
    Authorization and payment-mode checks still apply to every ticket action.
    """
    host = request.url.hostname
    aliases = {item.strip().lower() for item in os.getenv("PUBLIC_LEGACY_HOSTS", "").split(",") if item.strip()}
    if (host in aliases and urlsplit(public_url()).scheme == "https"
            and request.headers.get("origin") == f"https://{host}"
            and request.headers.get("sec-fetch-site", "same-origin") == "same-origin"):
        return
    same_origin(request)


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
    counts = dict(db.execute(select(Purchase.status, func.count()).where(
        Purchase.livemode.is_(cfg["livemode"])).group_by(Purchase.status)).all())
    total, first, last = db.execute(select(func.count(Interaction.id), func.min(Interaction.timestamp),
                                          func.max(Interaction.timestamp))).one()
    active = db.scalar(select(func.count(Entitlement.id)).where(
        Entitlement.livemode.is_(cfg["livemode"]), Entitlement.type == "ad_free", Entitlement.status == "active"))
    active += counts.get("paid",0) - db.scalar(select(func.count(Purchase.id)).where(Purchase.livemode.is_(cfg["livemode"]), Purchase.status=="paid", Purchase.single_device.is_(False)))
    devices = db.scalar(select(func.count(Device.id)).where(
        Device.livemode.is_(cfg["livemode"]), Device.revoked_at.is_(None),
        Device.last_seen_at >= billing.now() - timedelta(days=365)))
    processed = db.scalar(select(func.max(PaymentEvent.processed_at)))
    return {
        "payment_mode": cfg["mode"], "checkout_ready": cfg["ready"], "recovery_ready": len(os.getenv("APP_SECRET",""))>=32, "automatic_recovery_ready": mail_ready(),
        "legal_missing": __import__("legal").missing(), "public_url": public_url(), "webhook_url": public_url() + "/billing/webhook",
        "checks": {"app_secret": len(os.getenv("APP_SECRET", "")) >= 32,
                   "stripe_key": stripe_key_matches_mode(key,cfg['livemode']),
                   "webhook_secret": os.getenv("STRIPE_WEBHOOK_SECRET", "").startswith("whsec_"),
                   "https": public_url().startswith("https://"),
                   "live_enabled": os.getenv("LIVE_PAYMENTS_ENABLED") == "true", "purchase_offer_enabled": purchase_offer_enabled(), "legal_ready": __import__("legal").ready()},
        "purchases": {"paid": counts.get("paid", 0), "refunded": counts.get("refunded", 0),
                      "pending": counts.get("pending", 0), "active": active, "devices": devices,
                      "gross_active_cents": counts.get("paid", 0) * 200,
                      "last_event": processed.isoformat() if processed else None},
        "audience": {"events": total, "first": first.isoformat() if first else None,
                     "last": last.isoformat() if last else None, "legacy": legacy_summary()}
    }


def purchase_details(db, user, purchase):
    if purchase.single_device:
        device = db.scalar(select(Device).where(Device.purchase_id==purchase.id,Device.revoked_at.is_(None)))
        devices = [billing.device_view(device)] if device else []
    else:
        devices = [billing.device_view(d) for d in billing.active_devices(db,user.id)]
    return dict(reference=purchase.id, status=purchase.status, paid_at=purchase.paid_at.isoformat() if purchase.paid_at else None,
                single_device=purchase.single_device, devices=devices)


@router.get("/customer/{reference}")
def customer(reference: UUID, response: Response, db: Session = Depends(get_db), _=Depends(check_admin)):
    """Support reference is not an authentication credential; only admins can look it up."""
    private(response)
    cfg=settings()
    order=db.get(Purchase,str(reference))
    if order:
        if order.livemode!=cfg['livemode'] or not order.user_id:
            raise HTTPException(404,'Référence introuvable.')
        user=db.get(UserAccount,order.user_id)
        purchases=[order]
        active=order.status=='paid' and (order.single_device or bool(billing.entitlement(db,user.id)))
    else:
        user=db.get(UserAccount,str(reference))
        if not user:raise HTTPException(404,'Référence introuvable.')
        purchases=db.scalars(select(Purchase).where(Purchase.user_id==user.id,Purchase.livemode==cfg['livemode'],
                                                   Purchase.single_device.is_(False)).limit(20)).all()
        active=bool(billing.entitlement(db,user.id))
        if not purchases and not active:raise HTTPException(404,'Référence introuvable.')
    name,domain=user.email.rsplit('@',1)
    detail=[purchase_details(db,user,p) for p in purchases]
    devices=len(detail[0]['devices']) if order and order.single_device else len(billing.active_devices(db,user.id))
    return dict(reference=str(reference),email_hint=name[:1]+'•••@'+domain,
                ad_free=active,devices=devices,purchase_mode=cfg['mode'],
                device_limit=1 if order and order.single_device else 3,purchases=detail)


@router.get('/tickets')
def tickets(response:Response,db:Session=Depends(get_db),_=Depends(check_admin)):
    private(response)
    rows=db.scalars(select(SupportTicket).where(SupportTicket.livemode==settings()['livemode'])
                    .order_by(case((SupportTicket.status=='withdrawal_pending',0),else_=1),SupportTicket.created_at.desc()).limit(50)).all()
    result=[]
    for item in rows:
        user=db.scalar(select(UserAccount).where(UserAccount.email==item.email))
        matching=[]
        if user and item.status in ('pending','issued','withdrawal_pending'):
            query=select(Purchase).where(Purchase.user_id==user.id,Purchase.livemode==item.livemode,Purchase.status=='paid')
            if item.reference and item.reference!=user.id:
                query=query.where(Purchase.id==item.reference)
            elif item.reference==user.id:
                query=query.where(Purchase.single_device.is_(False))
            matching=[purchase_details(db,user,p) for p in db.scalars(query.order_by(Purchase.paid_at.desc()).limit(20))]
        result.append(dict(id=item.id,email=item.email,reference=item.reference,details=item.details,status=item.status,
                           created_at=item.created_at.isoformat(),purchase_id=item.purchase_id,
                           expires_at=item.expires_at.isoformat() if item.expires_at else None,
                           purchases=matching))
    return dict(tickets=result)


def gift_view(profile):
    return dict(reference=profile.id,active=billing.complimentary_active(profile),expired=billing.now()>=billing.utc(profile.expires_at),created_at=profile.created_at.isoformat())


@router.get('/profile/{reference}')
def read_profile(reference:UUID,response:Response,db:Session=Depends(get_db),_=Depends(check_admin)):
    private(response)
    profile=db.get(ComplimentaryProfile,str(reference))
    if not profile:raise HTTPException(404,'Profil introuvable.')
    return gift_view(profile)


class GiftInput(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    enabled:bool
    confirmed:Literal[True]


@router.post('/profile/{reference}/gift')
def change_gift(reference:UUID,data:GiftInput,request:Request,response:Response,db:Session=Depends(get_db),admin=Depends(check_admin)):
    ticket_origin(request);private(response)
    profile=db.scalar(select(ComplimentaryProfile).where(ComplimentaryProfile.id==str(reference)).with_for_update())
    if not profile or billing.utc(profile.expires_at)<=billing.now():
        raise HTTPException(404,'Profil introuvable ou expiré.')
    if data.enabled and not billing.complimentary_active(profile):
        profile.granted_at=billing.now();profile.revoked_at=None
    elif not data.enabled and billing.complimentary_active(profile):
        profile.revoked_at=billing.now()
    profile.updated_by=admin[:128]
    db.commit()
    return gift_view(profile)


class ReviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    purchase_id:UUID
    evidence:Literal['verified_receipt','verified_email']
    confirmed:Literal[True]
    legacy_device_id:UUID|None=None


@router.post('/tickets/{reference}/issue')
def issue(reference:UUID,data:ReviewInput,request:Request,response:Response,db:Session=Depends(get_db),admin=Depends(check_admin)):
    ticket_origin(request);private(response)
    # Lock purchase before ticket everywhere (redeem, reissue, refund).
    order=db.scalar(select(Purchase).where(Purchase.id==str(data.purchase_id)).with_for_update())
    ticket=db.scalar(select(SupportTicket).where(SupportTicket.id==str(reference)).with_for_update())
    if not order or not ticket or order.status!='paid' or order.livemode!=settings()['livemode'] or ticket.livemode!=order.livemode or ticket.status not in ('pending','issued'):
        raise HTTPException(404,'Ticket ou achat actif introuvable.')
    user=db.get(UserAccount,order.user_id)
    if not user or user.email!=ticket.email or (ticket.reference and ticket.reference not in
            ([order.id] if order.single_device else [order.id,user.id])):
        raise HTTPException(409,'L’adresse ou la référence du ticket ne correspond pas à cet achat.')
    if ticket.purchase_id and ticket.purchase_id!=order.id:
        raise HTTPException(409,'Ce ticket est déjà associé à un autre achat.')
    if order.single_device and data.legacy_device_id:
        raise HTTPException(422,'Un seul appareil est associé à ce nouvel achat.')
    if not order.single_device:
        if not billing.entitlement(db,user.id):
            raise HTTPException(409,'Aucun droit historique actif.')
        devices=billing.active_devices(db,user.id)
        if data.legacy_device_id and str(data.legacy_device_id) not in [d.id for d in devices]:
            raise HTTPException(409,'Appareil historique introuvable.')
        if len(devices)>=3 and not data.legacy_device_id:
            raise HTTPException(409,'Choisissez quel appareil historique remplacer.')
    # Supersede all unused codes for this purchase; no code stored in clear.
    db.execute(update(SupportTicket).where(SupportTicket.purchase_id==order.id,SupportTicket.id!=ticket.id,
               SupportTicket.status=='issued').values(status='superseded',code_hash=None))
    raw=secrets.token_urlsafe(32)
    ticket.purchase_id=order.id
    ticket.legacy_device_id=str(data.legacy_device_id) if data.legacy_device_id else None
    ticket.code_hash=billing.digest(raw)
    ticket.status='issued';ticket.expires_at=billing.now()+timedelta(hours=24)
    ticket.issued_by=admin[:128];ticket.verified_evidence=data.evidence
    db.commit()
    return dict(code=raw,expires_in_hours=24)


@router.post('/tickets/{reference}/close')
def close_ticket(reference:UUID,request:Request,response:Response,db:Session=Depends(get_db),_=Depends(check_admin)):
    ticket_origin(request);private(response)
    ticket=db.scalar(select(SupportTicket).where(SupportTicket.id==str(reference)).with_for_update())
    if not ticket or ticket.livemode!=settings()['livemode'] or ticket.status not in ('pending','issued','withdrawal_pending'):
        raise HTTPException(404,'Ticket en cours introuvable.')
    ticket.status='withdrawal_closed' if ticket.status=='withdrawal_pending' else 'closed';ticket.code_hash=None;db.commit()
    return dict(closed=True)
