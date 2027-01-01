"""Server-verified per-purchase Stripe rights and email recovery."""
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import smtplib
import ssl
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from uuid import uuid4

import requests
from fastapi import HTTPException
from sqlalchemy import select, func, delete, update
from sqlalchemy.exc import ProgrammingError, OperationalError
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from fuel_data import utc
from models import UserAccount, Entitlement, Device, Purchase, MagicLink, PaymentEvent, RefundedPayment, SensitiveRate, ComplimentaryProfile
from monetization import DEVICE_COOKIE, PROFILE_COOKIE, public_url, settings


STRIPE_CHECKOUT_API_VERSION = "2026-09-30.endive"
CHECKOUT_SESSION_SECONDS = 45 * 60
CHECKOUT_PROOF_SECONDS = 60 * 60

def now():
    return datetime.now(timezone.utc)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def insert_for(db, model):
    return (pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert)(model)


def normalize_email(value):
    if isinstance(value,str):value=value.strip()
    if not isinstance(value, str) or len(value) > 320 or any(c.isspace() for c in value) or value.count('@') != 1:
        raise ValueError('Invalid email')
    local, domain = value.rsplit('@',1)
    domain = domain.encode('idna').decode('ascii').lower()
    labels=domain.split('.')
    if not re.fullmatch(r"[\w.!#$%&'*+/=?^`{|}~-]{1,64}",local) or len(labels)<2 or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',label) for label in labels):
        raise ValueError('Invalid email')
    return local.lower()+'@'+domain


def rate_limit(db, scope, identity, limit, seconds=3600):
    secret = os.getenv('APP_SECRET', '')
    if len(secret) < 32:
        raise HTTPException(503, 'Service en cours de configuration.')
    bucket = int(time.time())//seconds
    key = hmac.new(secret.encode(),f'{scope}:{identity}:{bucket}'.encode(),hashlib.sha256).hexdigest()
    statement = insert_for(db,SensitiveRate).values(key=key,count=1,expires_at=now()+timedelta(seconds=seconds*2))
    count = db.scalar(statement.on_conflict_do_update(index_elements=['key'],set_={'count':SensitiveRate.count+1}).returning(SensitiveRate.count))
    db.execute(delete(SensitiveRate).where(SensitiveRate.expires_at < now()))
    db.commit()  # Limits survive a rejected/failed payment or authentication attempt.
    if count > limit:
        raise HTTPException(429,'Trop de demandes. Réessayez plus tard.',headers={'Retry-After':str(seconds)})


def entitlement(db, user_id):
    return db.scalar(select(Entitlement).where(Entitlement.user_id==user_id,Entitlement.type=='ad_free',Entitlement.livemode==settings()['livemode'],Entitlement.status=='active'))


def identity(db, raw, *, touch=True):
    if not raw or not isinstance(raw,str) or len(raw)>128:
        return None
    try:
        row = db.execute(select(Device,UserAccount,Entitlement.status,Purchase.status,Purchase.single_device).join(UserAccount,UserAccount.id==Device.user_id).outerjoin(
        Entitlement,(Entitlement.user_id==UserAccount.id)&(Entitlement.type=='ad_free')&(Entitlement.livemode==settings()['livemode'])).outerjoin(Purchase,(Purchase.id==Device.purchase_id)&(Purchase.user_id==Device.user_id)&(Purchase.livemode==Device.livemode)).where(
        Device.token_hash==digest(raw),Device.livemode==settings()['livemode'],Device.revoked_at.is_(None),Device.last_seen_at>=now()-timedelta(days=365))).first()
    except (ProgrammingError,OperationalError):
        if not touch:raise
        db.rollback()
        return None
    if row is None:
        return None
    device,user,status,purchase_status,single=row
    if device.purchase_id:
        status = 'active' if single and purchase_status=='paid' else 'inactive'
    if touch and utc(device.last_seen_at)<now()-timedelta(hours=1):
        # Do not extend a device that was revoked after the initial read.
        from sqlalchemy import update
        db.scalar(select(UserAccount).where(UserAccount.id==user.id).with_for_update())
        updated=db.execute(update(Device).where(Device.id==device.id,Device.revoked_at.is_(None),Device.last_seen_at>=now()-timedelta(days=365)).values(last_seen_at=now()))
        db.commit()
        if not updated.rowcount:
            return None
    return dict(device=device,user=user,ad_free=status=='active')


def complimentary_profile(db, raw):
    if not raw or not isinstance(raw,str) or len(raw)>128:
        return None
    return db.scalar(select(ComplimentaryProfile).where(ComplimentaryProfile.token_hash==digest(raw),ComplimentaryProfile.expires_at>now()))


def complimentary_active(profile):
    return bool(profile and profile.granted_at and not profile.revoked_at and utc(profile.expires_at)>now())


def is_ad_free(db, request, *, touch=True):
    paid=identity(db,request.cookies.get(DEVICE_COOKIE),touch=touch)
    if paid and paid['ad_free']:return True
    return complimentary_active(complimentary_profile(db,request.cookies.get(PROFILE_COOKIE)))


def active_devices(db,user_id):
    return db.scalars(select(Device).where(Device.user_id==user_id,Device.purchase_id.is_(None),Device.revoked_at.is_(None),
        Device.livemode==settings()['livemode'],Device.last_seen_at>=now()-timedelta(days=365)).order_by(Device.last_seen_at.desc())).all()


def device_view(device):
    return dict(id=device.id,label=device.label,last_seen_at=utc(device.last_seen_at).isoformat())


def device_label(agent):
    browser = next((name for token,name in [('Edg/','Edge'),('Firefox/','Firefox'),('Chrome/','Chrome'),('Safari/','Safari')] if token in agent),'Navigateur')
    platform = next((name for token,name in [('Android','Android'),('iPhone','iPhone'),('iPad','iPad'),('Windows','Windows'),('Macintosh','Mac'),('Linux','Linux')] if token in agent),'Appareil')
    return f'{browser} · {platform}'


def activate_device(db,user_id,label,raw=None,replace_device_id=None,email_verified=False):
    # Every activation/revocation takes the same per-user row lock before counting.
    user = db.scalar(select(UserAccount).where(UserAccount.id==user_id).with_for_update())
    if user is None or not entitlement(db,user_id):
        raise HTTPException(403,'Achat sans publicité non actif.')
    if raw:
        existing=db.scalar(select(Device).where(Device.token_hash==digest(raw)))
        if existing and existing.user_id==user_id and existing.purchase_id is None and existing.livemode==settings()['livemode'] and existing.revoked_at is None and utc(existing.last_seen_at)>=now()-timedelta(days=365):
            existing.last_seen_at=now()
            existing.email_verified=existing.email_verified or email_verified
            return raw,existing
        if existing or email_verified:
            raw=None  # Never adopt an attacker-chosen/other user's cookie during email recovery.
    devices=active_devices(db,user_id)
    if replace_device_id:
        replace=next((d for d in devices if d.id==replace_device_id),None)
        if replace is None:
            raise HTTPException(400,'Appareil à remplacer invalide.')
        replace.revoked_at=now();devices.remove(replace)
    if len(devices)>=3:
        detail=dict(code='device_limit',message='Trois appareils actifs. Restaurez votre achat par e-mail pour en remplacer un.')
        if email_verified:detail.update(message='Trois appareils actifs. Choisissez un appareil à remplacer.',devices=[device_view(d) for d in devices])
        raise HTTPException(409,detail=detail)
    raw=raw or secrets.token_urlsafe(32)
    device=Device(id=str(uuid4()),user_id=user_id,token_hash=digest(raw),label=label,email_verified=email_verified,livemode=settings()['livemode'],first_seen_at=now(),last_seen_at=now())
    db.add(device);user.last_login_at=now();db.flush()
    return raw,device



def activate_single(db, order, label, raw, *, transfer=False):
    """Caller holds the purchase row lock. Unique active purchase index also protects concurrent activation."""
    if not order.single_device or order.status!='paid' or order.livemode!=settings()['livemode']:
        raise HTTPException(403,'Achat sans publicité non actif.')
    # An active device is reserved until a verified transfer; expiration is not a second licence.
    existing=db.scalar(select(Device).where(Device.purchase_id==order.id,Device.revoked_at.is_(None)).with_for_update())
    if existing is not None and not transfer:
        if existing.token_hash==digest(raw) and utc(existing.last_seen_at)>=now()-timedelta(days=365):
            existing.last_seen_at=now()
            return raw,existing
        raise HTTPException(403,'Cet achat est déjà associé à un navigateur. Contactez le support.')
    if order.activation_consumed_at and not transfer:
        raise HTTPException(403,'Cet achat a déjà été activé. Contactez le support.')
    if existing is not None:
        existing.revoked_at=now()
        db.flush()
    device=Device(id=str(uuid4()),user_id=order.user_id,purchase_id=order.id,
                  token_hash=digest(raw),label=label,email_verified=False,
                  livemode=order.livemode,first_seen_at=now(),last_seen_at=now())
    order.activation_consumed_at=now()
    db.add(device);db.flush()
    return raw,device


def stripe_checkout(order,return_origin=None):
    cfg=settings()
    if not cfg['ready']:
        raise HTTPException(503,'Le paiement n’est pas encore configuré.')
    base=public_url()
    from urllib.parse import urlsplit
    configured=urlsplit(base)
    local_origins={f'{configured.scheme}://{host}:{configured.port or 80}' for host in ('127.0.0.1','localhost')}
    if configured.hostname in ('127.0.0.1','localhost') and return_origin in local_origins:base=return_origin
    # Derive expiry from the immutable order creation time, so Stripe retries
    # use identical idempotency parameters. The browser proof outlives it.
    expires_at = int(utc(order.created_at).timestamp()) + CHECKOUT_SESSION_SECONDS
    if int(now().timestamp()) >= expires_at:
        raise HTTPException(409, 'Session de paiement expirée. Si vous avez payé, contactez le support sans repayer.')
    data={'expires_at':expires_at,'mode':'payment','allowed_payment_method_types[0]':'card','locale':'fr',
          'adaptive_pricing[enabled]':'false','automatic_tax[enabled]':'false',
          'line_items[0][price_data][currency]':'eur','line_items[0][price_data][unit_amount]':'200',
          'line_items[0][price_data][product_data][name]':'Fuellytics Sans Pub',
          'line_items[0][quantity]':'1','client_reference_id':order.id,
          'metadata[fuellytics_order_id]':order.id,'metadata[product]':'ad_free',
          'payment_intent_data[metadata][fuellytics_order_id]':order.id,
          'success_url':base+'/account?checkout=success&session_id={CHECKOUT_SESSION_ID}',
          'cancel_url':base+'/account?checkout=cancel'}
    if order.legal_terms_version:
        data['metadata[legal_terms_version]'] = order.legal_terms_version
    try:
        response=requests.post('https://api.stripe.com/v1/checkout/sessions',data=data,
            auth=(os.environ['STRIPE_SECRET_KEY'],''),headers={'Idempotency-Key':'fuellytics-'+order.id,'Stripe-Version':STRIPE_CHECKOUT_API_VERSION},timeout=(5,15),allow_redirects=False)
        response.raise_for_status()
        value=response.json()
        target=urlsplit(value['url'])
        if not str(value['id']).startswith('cs_') or target.scheme!='https' or target.hostname!='checkout.stripe.com' or bool(value.get('livemode'))!=cfg['livemode']:
            raise ValueError('Invalid checkout response')
        return value
    except (requests.RequestException,ValueError,KeyError,TypeError) as exc:
        # Never log the exception message, Stripe response body or payment credentials.
        upstream=getattr(exc,'response',None)
        status_code=upstream.status_code if upstream is not None else None
        logging.getLogger(__name__).warning('Stripe Checkout failed: %s (HTTP %s)',type(exc).__name__,status_code)
        raise HTTPException(502,'Le paiement est momentanément indisponible. Réessayez.') from None


def verify_stripe(raw,signature):
    secret=os.getenv('STRIPE_WEBHOOK_SECRET','')
    if not secret:
        raise HTTPException(503,'Paiement non configuré.')
    try:
        parts=[p.split('=',1) for p in signature.split(',')]
        timestamps=[v for k,v in parts if k=='t']
        signatures=[v for k,v in parts if k=='v1']
        if len(timestamps)!=1 or abs(time.time()-int(timestamps[0]))>300:
            raise ValueError()
        expected=hmac.new(secret.encode(),timestamps[0].encode()+b'.'+raw,hashlib.sha256).hexdigest()
        if not any(hmac.compare_digest(expected,value) for value in signatures):
            raise ValueError()
        event=json.loads(raw)
        if not isinstance(event,dict) or not re.fullmatch(r'evt_[A-Za-z0-9_]{1,240}',event.get('id','')):
            raise ValueError()
        if type(event.get('livemode')) is not bool or event['livemode']!=settings()['livemode']:
            raise ValueError()
        return event
    except (ValueError,TypeError,KeyError,AttributeError):
        raise HTTPException(400,'Signature de paiement invalide.') from None


def fulfill(db,event):
    kind=event.get('type','')
    if not isinstance(kind,str) or len(kind)>80:
        raise HTTPException(400,'Événement invalide.')
    claimed=db.scalar(insert_for(db,PaymentEvent).values(id=event['id'],type=kind,processed_at=now()).on_conflict_do_nothing(index_elements=['id']).returning(PaymentEvent.id))
    if not claimed:
        return
    payload=event.get('data',{})
    obj=payload.get('object',{}) if isinstance(payload,dict) else None
    if not isinstance(obj,dict):raise HTTPException(400,'Événement invalide.')
    if kind in ('checkout.session.completed','checkout.session.async_payment_succeeded'):
        if obj.get('payment_status')!='paid':
            return
        if obj.get('amount_total')!=200 or obj.get('currency')!='eur' or obj.get('mode')!='payment' or obj.get('metadata',{}).get('product')!='ad_free':
            raise HTTPException(400,'Paiement incompatible avec ce produit.')
        order_id=obj.get('metadata',{}).get('fuellytics_order_id')
        order=db.scalar(select(Purchase).where(Purchase.id==order_id).with_for_update())
        if not order or obj.get('client_reference_id')!=order.id or order.livemode!=event['livemode']:
            raise HTTPException(400,'Commande inconnue.')
        if order.legal_terms_version and obj.get('metadata',{}).get('legal_terms_version')!=order.legal_terms_version:
            raise HTTPException(400,'Version contractuelle incompatible.')
        session_id,payment_id=obj.get('id',''),obj.get('payment_intent','')
        if not isinstance(session_id,str) or not session_id.startswith('cs_') or not isinstance(payment_id,str) or not payment_id.startswith('pi_'):
            raise HTTPException(400,'Identifiants de paiement invalides.')
        if order.stripe_session_id and order.stripe_session_id!=session_id:
            raise HTTPException(400,'Session incompatible.')
        if order.payment_id and order.payment_id!=payment_id:
            raise HTTPException(400,'Paiement incompatible.')
        if order.status in ('paid','refunded'):
            return
        try:
            email=normalize_email(obj.get('customer_details',{}).get('email'))
        except (ValueError,AttributeError,UnicodeError):
            raise HTTPException(400,'Identité de paiement invalide.') from None
        db.execute(insert_for(db,UserAccount).values(id=str(uuid4()),email=email,created_at=now()).on_conflict_do_nothing(index_elements=['email']))
        user=db.scalar(select(UserAccount).where(UserAccount.email==email).with_for_update())
        order.user_id=user.id;order.stripe_session_id=session_id;order.payment_id=payment_id;order.paid_at=now()
        order.status='refunded' if db.get(RefundedPayment,payment_id) else 'paid'
        if order.status=='paid' and not order.single_device:
            row=insert_for(db,Entitlement).values(id=str(uuid4()),user_id=user.id,type='ad_free',status='active',livemode=order.livemode,provider='stripe',provider_payment_id=payment_id,purchased_at=now())
            db.execute(row.on_conflict_do_update(index_elements=['user_id','type','livemode'],set_={'status':'active'}))
    elif kind=='charge.refunded' and obj.get('refunded') is True:
        payment_id=obj.get('payment_intent','')
        if not isinstance(payment_id,str) or not payment_id.startswith('pi_'):
            raise HTTPException(400,'Remboursement invalide.')
        db.execute(insert_for(db,RefundedPayment).values(payment_id=payment_id,observed_at=now()).on_conflict_do_nothing(index_elements=['payment_id']))
        order=db.scalar(select(Purchase).where(Purchase.payment_id==payment_id).with_for_update())
        if order and order.user_id:
            db.scalar(select(UserAccount).where(UserAccount.id==order.user_id).with_for_update())
            order.status='refunded';db.flush()
            if order.single_device:
                db.execute(update(Device).where(Device.purchase_id==order.id,Device.revoked_at.is_(None)).values(revoked_at=now()))
                return
            remaining=db.scalar(select(func.count()).select_from(Purchase).where(Purchase.user_id==order.user_id,Purchase.livemode==order.livemode,Purchase.single_device.is_(False),Purchase.status=='paid'))
            if not remaining:
                ent=entitlement(db,order.user_id)
                if ent:ent.status='refunded'


def deliver_contract(bind,order_id,session_id,payment_id):
    """Retries on signed webhook redelivery without reversing confirmed payment."""
    from sqlalchemy.orm import Session
    with Session(bind) as db:
        order=db.scalar(select(Purchase).where(Purchase.id==order_id,Purchase.stripe_session_id==session_id,Purchase.payment_id==payment_id,Purchase.livemode.is_(True)).with_for_update())
        if not order or not order.legal_terms_html or order.legal_receipt_sent_at or order.status not in ('paid','refunded'):
            return
        user=db.get(UserAccount,order.user_id)
        if not user:raise HTTPException(503,'Confirmation contractuelle temporairement indisponible.')
        message=EmailMessage()
        message['Subject']='Fuellytics — confirmation de votre achat Sans Pub'
        message['From']=os.environ.get('MAIL_FROM','')
        message['To']=user.email
        message.set_content('Votre achat unique Fuellytics Sans Pub de 2 EUR TTC a été confirmé.\nRéférence : '+order.id+'\nDate et heure : '+utc(order.paid_at).isoformat()+'\nConditions acceptées : '+order.legal_terms_version+' (document joint).\nUn seul appareil actif. Retrouvez votre achat : '+public_url()+'/account\nPour vous rétracter : '+public_url()+'/retractation')
        message.add_attachment(order.legal_terms_html.encode('utf-8'),maintype='text',subtype='html',filename='Fuellytics-CGV-'+order.legal_terms_version+'.html')
        try:send_service_mail(message)
        except Exception:
            logging.getLogger(__name__).warning('Contract confirmation delivery failed')
            raise HTTPException(503,'Confirmation contractuelle en attente.') from None
        order.legal_receipt_sent_at=now()
        db.commit()


def send_magic(email,token):
    message=EmailMessage()
    message['Subject']='Votre accès Fuellytics Sans Pub'
    message['From']=os.environ['MAIL_FROM'];message['To']=email
    message.set_content('Retrouvez votre achat Sans Pub avec ce lien personnel à usage unique, valable 15 minutes :\n\n'+public_url()+'/account#magic='+token+'\n\nSi vous n’avez pas demandé ce lien, ignorez ce message.')
    send_service_mail(message)


def send_service_mail(message):
    context=ssl.create_default_context()
    smtp_class=smtplib.SMTP_SSL if os.getenv('SMTP_TLS_MODE','starttls')=='ssl' else smtplib.SMTP
    kwargs={'context':context} if smtp_class is smtplib.SMTP_SSL else {}
    with smtp_class(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','587')),timeout=8,**kwargs) as smtp:
        if os.getenv('SMTP_TLS_MODE','starttls')=='starttls':smtp.starttls(context=context)
        elif os.getenv('SMTP_TLS_MODE')!='ssl':raise RuntimeError('TLS required')
        if os.getenv('SMTP_USER'):smtp.login(os.environ['SMTP_USER'],os.environ.get('SMTP_PASSWORD',''))
        smtp.send_message(message)


def deliver_magic(bind,email,token,link_id):
    # Execute after the generic HTTP response; neither tokens nor delivery errors
    # are exposed to the caller. An interrupted delivery can be requested again.
    try:
        send_magic(email,token)
    except (OSError,ValueError,RuntimeError):
        import logging
        from sqlalchemy.orm import Session
        from sqlalchemy import update
        logging.getLogger('fuellytics.account').warning('recovery_delivery_failed')
        with Session(bind) as db:
            db.execute(update(MagicLink).where(MagicLink.id==link_id).values(used_at=now()))
            db.commit()
