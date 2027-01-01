from public_pages import apply_public_chrome
import hashlib
import hmac
import os
import secrets
from datetime import timedelta
from uuid import UUID, uuid4
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request, Response, HTTPException, Header, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
import billing
from fuel_data import utc
from models import Purchase, UserAccount, Device, MagicLink, SupportTicket, ComplimentaryProfile
from monetization import DEVICE_COOKIE, PROFILE_COOKIE, CHECKOUT_COOKIE, CONSENT_COOKIE, CONSENT_SECONDS, public_url, settings, mail_ready, consent_value, analytics_allowed, purchase_offer_enabled

from advertising import campaign

router=APIRouter(tags=['account'])


def same_origin(request):
    origin=request.headers.get('origin')
    allowed={public_url()}
    configured=urlsplit(public_url())
    if configured.hostname in ('127.0.0.1','localhost'):
        allowed.add(f'{configured.scheme}://localhost:{configured.port or 80}')
        allowed.add(f'{configured.scheme}://127.0.0.1:{configured.port or 80}')
    if origin not in allowed:
        raise HTTPException(403,'Origine de la demande invalide.')


def private(response):
    response.headers['Cache-Control']='private, no-store'
    vary=[v.strip() for v in response.headers.get('Vary','').split(',') if v.strip()]
    if not any(v.lower()=='cookie' for v in vary):vary.append('Cookie')
    response.headers['Vary']=', '.join(vary)
    response.headers['Referrer-Policy']='no-referrer'


def cookie(response,name,value,age,httponly=True):
    response.set_cookie(name,value,max_age=age,httponly=httponly,secure=urlsplit(public_url()).scheme=='https',samesite='lax',path='/')


def limit(request,db,scope,limit=10):
    billing.rate_limit(db,scope,request.client.host if request.client else 'unknown',limit)


def current(request,db):
    return billing.identity(db,request.cookies.get(DEVICE_COOKIE))


def required(request,db):
    who=current(request,db)
    if not who:raise HTTPException(401,'Contactez le support pour restaurer votre achat.')
    return who


def status(request,db):
    who=current(request,db)
    cfg=settings()
    profile=billing.complimentary_profile(db,request.cookies.get(PROFILE_COOKIE))
    gifted=billing.complimentary_active(profile)
    free=bool(who and who['ad_free']) or gifted
    return dict(ad_free=free,gift_ad_free=gifted,profile_reference=profile.id if profile else None,purchase_offer_enabled=purchase_offer_enabled(),checkout_ready=cfg['ready'],recovery_ready=len(os.getenv('APP_SECRET',''))>=32,legacy_recovery_ready=mail_ready(),automatic_recovery_ready=mail_ready(),
        payment_mode=cfg['mode'],price_cents=200,currency='eur',campaign=None if free else campaign(db),
        analytics=analytics_allowed(request),account=None if not who else dict(email=who['user'].email, support_reference=who['device'].purchase_id or who['user'].id, legacy=who['device'].purchase_id is None,
        email_verified=who['device'].email_verified,current_device_id=who['device'].id,
        devices=[billing.device_view(d) for d in billing.active_devices(db,who['user'].id)] if who['device'].email_verified and not who['device'].purchase_id else [billing.device_view(who['device'])]))


@router.get('/account',response_class=HTMLResponse)
def account_page(response:Response):
    private(response)
    offer=purchase_offer_enabled()
    with open('templates/account.html',encoding='utf-8') as f:
        html=f.read().replace('data-offer-default', '' if offer else 'hidden').replace('data-restore-default','hidden' if offer else '')
    if not offer:html=html.replace('Votre véhicule, vos préférences et votre accès Sans Pub.','Votre véhicule, vos préférences et votre confidentialité.')
    return apply_public_chrome(html,'/account')


@router.get('/monetization/status')
def account_status(request:Request,response:Response,db:Session=Depends(get_db)):
    private(response)
    data=status(request,db)
    if data['account'] and data['ad_free'] and DEVICE_COOKIE in request.cookies:
        cookie(response,DEVICE_COOKIE,request.cookies[DEVICE_COOKIE],365*86400)
    if data['profile_reference'] and PROFILE_COOKIE in request.cookies:
        profile=billing.complimentary_profile(db,request.cookies[PROFILE_COOKIE])
        if profile and utc(profile.expires_at)<billing.now()+timedelta(days=30):
            profile.expires_at=billing.now()+timedelta(days=365);db.commit()
            cookie(response,PROFILE_COOKIE,request.cookies[PROFILE_COOKIE],365*86400)
    return data


@router.post('/account/profile')
def profile_create(request:Request,response:Response,db:Session=Depends(get_db)):
    same_origin(request);private(response)
    limit(request,db,'profile-create',8)
    raw=request.cookies.get(PROFILE_COOKIE)
    profile=billing.complimentary_profile(db,raw)
    if not profile:
        raw=secrets.token_urlsafe(32)
        profile=ComplimentaryProfile(id=str(uuid4()),token_hash=billing.digest(raw),created_at=billing.now(),expires_at=billing.now()+timedelta(days=365))
        db.add(profile)
    else:
        profile.expires_at=billing.now()+timedelta(days=365)
    db.commit()
    cookie(response,PROFILE_COOKIE,raw,365*86400)
    return dict(reference=profile.id,ad_free=billing.complimentary_active(profile))


class PrivacyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    analytics:bool
    basic:bool|None=None


@router.post('/privacy/preferences')
def privacy_preferences(data:PrivacyInput,request:Request,response:Response):
    same_origin(request);private(response)
    cookie(response,CONSENT_COOKIE,consent_value(data.analytics),CONSENT_SECONDS,httponly=False)
    if data.basic is not None:
        cookie(response,'fuellytics_audience_basic','on' if data.basic else 'off',CONSENT_SECONDS,httponly=False)
    return dict(analytics=data.analytics)


@router.get('/ads/banner')
def ad_banner(request:Request,response:Response,db:Session=Depends(get_db)):
    private(response)
    value=None if billing.is_ad_free(db,request) else campaign(db)
    if value is None:return Response(status_code=204,headers=dict(response.headers))
    return value


@router.post('/billing/checkout')
def start_checkout(request:Request,request_key:str=Header(alias='Idempotency-Key'),db:Session=Depends(get_db)):
    same_origin(request)
    if not settings()['ready']:raise HTTPException(503,'Le paiement n’est pas encore configuré.')
    from legal import VERSION
    if settings()['livemode'] and request.headers.get('X-Legal-Terms-Version') != VERSION:
        raise HTTPException(422,'Acceptez les conditions générales de vente avant de commander.')
    limit(request,db,'checkout',10)
    if billing.is_ad_free(db,request):raise HTTPException(409,'Cet appareil bénéficie déjà du sans publicité.')
    try:request_key=str(UUID(request_key))
    except ValueError:raise HTTPException(422,'Identifiant de demande invalide.') from None
    raw=request.cookies.get(CHECKOUT_COOKIE) or secrets.token_urlsafe(32)
    if len(raw)>128:raise HTTPException(400,'Session de paiement invalide.')
    browser_hash=billing.digest(raw)
    terms={}
    if settings()['livemode']:
        from routes.legal_pages import sales
        terms=dict(legal_terms_version=VERSION,legal_terms_html=sales().body.decode('utf-8'))
    db.execute(billing.insert_for(db,Purchase).values(id=str(uuid4()),request_key=request_key,browser_hash=browser_hash,
        status='pending',livemode=settings()['livemode'],created_at=billing.now(),single_device=True,**terms).on_conflict_do_nothing(index_elements=['request_key']))
    db.commit()
    order=db.scalar(select(Purchase).where(Purchase.request_key==request_key))
    if order.browser_hash!=browser_hash or order.livemode!=settings()['livemode']:raise HTTPException(403,'Cette demande appartient à un autre navigateur.')
    if order.status=='paid':
        response=JSONResponse(dict(activation_session_id=order.stripe_session_id))
        cookie(response,CHECKOUT_COOKIE,raw,billing.CHECKOUT_PROOF_SECONDS);private(response);return response
    if order.status!='pending':raise HTTPException(409,'Cette demande de paiement a déjà été traitée.')
    try:
        checkout=billing.stripe_checkout(order,request.headers.get('origin'))
        # A very fast webhook may already have associated this session.
        db.refresh(order)
        if order.stripe_session_id and order.stripe_session_id!=checkout['id']:raise HTTPException(409,'Session incompatible.')
        order.stripe_session_id=checkout['id'];db.commit()
        response=JSONResponse(dict(url=checkout['url']))
    except HTTPException as exc:
        db.rollback();response=JSONResponse(dict(detail=exc.detail),status_code=exc.status_code)
    cookie(response,CHECKOUT_COOKIE,raw,billing.CHECKOUT_PROOF_SECONDS);private(response)
    return response


class ActivateInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    session_id:str=Field(min_length=4,max_length=255,pattern=r'^cs_[A-Za-z0-9_]+$')


@router.post('/billing/activate')
def activate_purchase(data:ActivateInput,request:Request,response:Response,db:Session=Depends(get_db)):
    same_origin(request);private(response);limit(request,db,'purchase-activate',40)
    proof=request.cookies.get(CHECKOUT_COOKIE,'')
    if not proof or len(proof)>128:raise HTTPException(403,'Ce navigateur ne correspond pas à cet achat.')
    order=db.scalar(select(Purchase).where(Purchase.stripe_session_id==data.session_id,
        Purchase.browser_hash==billing.digest(proof),Purchase.livemode==settings()['livemode']).with_for_update())
    if not order:raise HTTPException(403,'Ce navigateur ne correspond pas à cet achat.')
    if order.status=='pending':response.status_code=202;return dict(pending=True)
    if order.status!='paid':raise HTTPException(403,'Paiement non actif.')
    raw=hmac.new(os.environ['APP_SECRET'].encode(),f'purchase-device:{order.id}:{proof}'.encode(),hashlib.sha256).hexdigest()
    label=billing.device_label(request.headers.get('user-agent',''))
    who=billing.identity(db,request.cookies.get(DEVICE_COOKIE),touch=False)
    if who and who['ad_free'] and who['device'].token_hash!=billing.digest(raw):
        raise HTTPException(409,'Ce navigateur possède déjà un achat actif. Contactez le support pour transférer le nouvel achat.')
    if order.single_device:
        raw,device=billing.activate_single(db,order,label,raw)
    else:
        if order.activation_consumed_at:
            device=db.scalar(select(Device).where(Device.token_hash==billing.digest(raw),Device.revoked_at.is_(None)))
            if not device:raise HTTPException(403,'Cet accès a été révoqué. Contactez le support.')
        raw,device=billing.activate_device(db,order.user_id,label,raw=raw)
        order.activation_consumed_at=billing.now()
    device_id=device.id
    db.commit()
    cookie(response,DEVICE_COOKIE,raw,365*86400)
    return dict(ad_free=True,device_id=device_id)


@router.post('/billing/webhook')
async def stripe_webhook(request:Request,db:Session=Depends(get_db)):
    raw=bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>256*1024:raise HTTPException(413,'Événement trop volumineux.')
    event=billing.verify_stripe(bytes(raw),request.headers.get('stripe-signature',''))
    try:
        billing.fulfill(db,event);db.commit()
    except Exception:
        db.rollback();raise
    # A payment remains fulfilled even when email delivery temporarily fails.
    # Stripe retries the signed webhook; the per-order receipt timestamp prevents repeat sends.
    from starlette.concurrency import run_in_threadpool
    if event.get('type') in ('checkout.session.completed','checkout.session.async_payment_succeeded') and event.get('livemode') is True:
        obj=event.get('data',{}).get('object',{})
        if obj.get('payment_status')=='paid':
            await run_in_threadpool(billing.deliver_contract,db.bind,obj.get('client_reference_id'),obj.get('id'),obj.get('payment_intent'))
    return dict(received=True)


def recoverable_purchases(db,user_id):
    return db.scalars(select(Purchase).where(Purchase.user_id==user_id,
        Purchase.single_device.is_(True),Purchase.status=='paid',
        Purchase.livemode==settings()['livemode']).order_by(Purchase.paid_at.desc(),Purchase.id)).all()


def verified_magic(db,token,*,lock=False):
    found=db.scalar(select(MagicLink).where(MagicLink.token_hash==billing.digest(token),MagicLink.livemode==settings()['livemode']))
    if not found:raise HTTPException(400,'Lien expiré ou déjà utilisé.')
    if lock:
        db.scalar(select(UserAccount).where(UserAccount.id==found.user_id).with_for_update())
        found=db.scalar(select(MagicLink).where(MagicLink.id==found.id).with_for_update().execution_options(populate_existing=True))
    if found.used_at or utc(found.expires_at)<=billing.now():raise HTTPException(400,'Lien expiré ou déjà utilisé.')
    return found


class RecoveryInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    email:str=Field(min_length=3,max_length=320)


@router.post('/account/recovery')
def request_recovery(data:RecoveryInput,request:Request,response:Response,background:BackgroundTasks,db:Session=Depends(get_db)):
    same_origin(request);private(response)
    if not mail_ready():raise HTTPException(503,'La restauration par e-mail n’est pas encore configurée.')
    limit(request,db,'recovery-ip',8)
    try:email=billing.normalize_email(data.email)
    except (ValueError,UnicodeError):raise HTTPException(422,'Adresse e-mail invalide.') from None
    billing.rate_limit(db,'recovery-email',email,3)
    user=db.scalar(select(UserAccount).where(UserAccount.email==email))
    if user and (billing.entitlement(db,user.id) or recoverable_purchases(db,user.id)):
        raw=secrets.token_urlsafe(32)
        link=MagicLink(id=str(uuid4()),user_id=user.id,token_hash=billing.digest(raw),livemode=settings()['livemode'],expires_at=billing.now()+timedelta(minutes=15))
        db.add(link);db.commit()
        background.add_task(billing.deliver_magic,db.get_bind(),email,raw,link.id)
    return dict(message='Si cette adresse correspond à un achat actif, vérifiez votre boîte e-mail et les indésirables.')


class MagicInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    token:str=Field(min_length=32,max_length=128)
    replace_device_id:str|None=Field(default=None,max_length=36)
    purchase_id:UUID|None=None
    legacy:bool=False


@router.post('/account/recovery/options')
def recovery_options(data:MagicInput,request:Request,response:Response,db:Session=Depends(get_db)):
    same_origin(request);private(response);limit(request,db,'recovery-options',15)
    link=verified_magic(db,data.token)
    orders=recoverable_purchases(db,link.user_id)
    purchases=[]
    for order in orders:
        device=db.scalar(select(Device).where(Device.purchase_id==order.id,Device.revoked_at.is_(None)))
        purchases.append(dict(id=order.id,paid_at=utc(order.paid_at or order.created_at).isoformat(),
                              device=device.label if device else None,
                              last_seen_at=utc(device.last_seen_at).isoformat() if device else None))
    return dict(purchases=purchases,legacy=bool(billing.entitlement(db,link.user_id)))


@router.post('/account/activate')
def activate_magic(data:MagicInput,request:Request,response:Response,db:Session=Depends(get_db)):
    same_origin(request);private(response);limit(request,db,'magic-activate',15)
    who=billing.identity(db,request.cookies.get(DEVICE_COOKIE),touch=False)
    if who and who['ad_free'] and (who['device'].purchase_id or data.purchase_id):
        raise HTTPException(409,'Cet appareil possède déjà un achat actif.')
    # Lock purchase before user/link, matching webhook/refund and manual transfer lock order.
    label=billing.device_label(request.headers.get('user-agent',''))
    if data.purchase_id:
        if data.legacy or data.replace_device_id:raise HTTPException(422,'Choix d’achat invalide.')
        candidate=verified_magic(db,data.token)
        order=db.scalar(select(Purchase).where(Purchase.id==str(data.purchase_id),
            Purchase.user_id==candidate.user_id,Purchase.single_device.is_(True),
            Purchase.status=='paid',Purchase.livemode==candidate.livemode).with_for_update().execution_options(populate_existing=True))
        if not order:raise HTTPException(400,'Achat introuvable ou non actif.')
        link=verified_magic(db,data.token,lock=True)
        raw,device=billing.activate_single(db,order,label,secrets.token_urlsafe(32),transfer=True)
    else:
        link=verified_magic(db,data.token,lock=True)
        if not data.legacy and recoverable_purchases(db,link.user_id):
            raise HTTPException(409,'Choisissez l’achat à restaurer.')
        raw,device=billing.activate_device(db,link.user_id,label,
            raw=request.cookies.get(DEVICE_COOKIE),replace_device_id=data.replace_device_id,email_verified=True)
    link.used_at=billing.now()
    # Other links issued before this successful transfer must not move the licence again.
    from sqlalchemy import update
    db.execute(update(MagicLink).where(MagicLink.user_id==link.user_id,MagicLink.livemode==link.livemode,
        MagicLink.id!=link.id,MagicLink.used_at.is_(None)).values(used_at=billing.now()))
    device_id=device.id;db.commit();cookie(response,DEVICE_COOKIE,raw,365*86400)
    return dict(ad_free=True,device_id=device_id)


@router.post('/account/devices/{device_id}/revoke')
def revoke_device(device_id:str,request:Request,response:Response,db:Session=Depends(get_db)):
    same_origin(request);private(response);limit(request,db,'device-revoke',20)
    who=required(request,db)
    if device_id!=who['device'].id and not who['device'].email_verified:raise HTTPException(403,'Confirmez votre adresse par un lien e-mail pour gérer les autres appareils.')
    db.scalar(select(UserAccount).where(UserAccount.id==who['user'].id).with_for_update())
    device=db.scalar(select(Device).where(Device.id==device_id,Device.user_id==who['user'].id).with_for_update())
    if not device or (device_id!=who['device'].id and (device.purchase_id or who['device'].purchase_id)):
        raise HTTPException(404,'Appareil introuvable.')
    device.revoked_at=billing.now();db.commit()
    if device_id==who['device'].id:response.delete_cookie(DEVICE_COOKIE,path='/')
    return dict(revoked=True)

class TicketInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    email:str=Field(min_length=3,max_length=320)
    reference:UUID|None=None
    details:str=Field(default='',max_length=500)


@router.post('/account/support',status_code=201)
def support_ticket(data:TicketInput,request:Request,response:Response,db:Session=Depends(get_db)):
    """Never reveal whether an email or reference exists. Operator verifies evidence manually."""
    same_origin(request);private(response);limit(request,db,'support-ip',6)
    try:email=billing.normalize_email(data.email)
    except (ValueError,UnicodeError):raise HTTPException(422,'Adresse e-mail invalide.') from None
    billing.rate_limit(db,'support-email',email,3)
    ticket=SupportTicket(id=str(uuid4()),email=email,reference=str(data.reference) if data.reference else None,
        details=data.details.strip(),livemode=settings()['livemode'],status='pending',created_at=billing.now())
    db.add(ticket);db.commit()
    return dict(ticket_reference=ticket.id,message='Demande transmise à l’assistance. Gardez cette référence de ticket.')


class WithdrawalInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=1,max_length=120)
    email:str=Field(min_length=3,max_length=320)
    reference:UUID|None=None
    purchase_date:str|None=Field(default=None,pattern=r'^\d{4}-\d{2}-\d{2}$')


@router.post('/account/withdrawal',status_code=201)
def withdraw(data:WithdrawalInput,request:Request,response:Response,request_key:str=Header(alias='Idempotency-Key'),db:Session=Depends(get_db)):
    """Accept a declaration without requiring a login or proof; verify before any refund."""
    from datetime import date
    from email.message import EmailMessage
    import logging
    same_origin(request);private(response)
    if not mail_ready():raise HTTPException(503,'Le formulaire est temporairement indisponible. Contactez le vendeur par e-mail ou courrier.')
    try:
        email=billing.normalize_email(data.email)
        key=str(UUID(request_key))
        if data.purchase_date:date.fromisoformat(data.purchase_date)
        name=' '.join(data.name.split())
        if not name:raise ValueError()
    except (ValueError,UnicodeError):raise HTTPException(422,'Vérifiez votre nom, votre e-mail et la date.') from None
    limit(request,db,'withdrawal-ip',8)
    billing.rate_limit(db,'withdrawal-email',email,4)
    details='Rétractation Sans Pub — '+name+' ; date indiquée : '+(data.purchase_date or 'non renseignée')
    ref=str(data.reference) if data.reference else None
    mode=settings()['livemode']
    db.execute(billing.insert_for(db,SupportTicket).values(id=key,email=email,reference=ref,details=details,livemode=mode,status='withdrawal_pending',created_at=billing.now()).on_conflict_do_nothing(index_elements=['id']))
    db.commit()
    ticket=db.get(SupportTicket,key)
    if not ticket or ticket.email!=email or ticket.reference!=ref or ticket.details!=details or ticket.livemode!=mode or ticket.status not in ('withdrawal_pending','withdrawal_closed'):
        raise HTTPException(409,'Cette référence de demande est déjà utilisée.')
    received=utc(ticket.created_at).isoformat()
    message=EmailMessage()
    message['Subject']='Fuellytics — accusé de rétractation'
    message['From']=os.environ['MAIL_FROM'];message['To']=email
    message.set_content('Votre déclaration de rétractation pour Fuellytics Sans Pub a été enregistrée.\nDate et heure : '+received+'\nRéférence : '+key+'\n'+details+'\nRéférence d’achat indiquée : '+(ref or 'non renseignée')+'\nLe remboursement sera traité après vérification de l’achat. Cet accusé ne confirme ni l’existence d’un achat ni son remboursement. Si vous n’êtes pas à l’origine de la demande, ignorez ce message.')
    sent=False
    try:
        billing.send_service_mail(message)
        sent=True
    except Exception:
        logging.getLogger(__name__).warning('Withdrawal acknowledgment delivery failed')
    return dict(ticket_reference=key,received_at=received,email_sent=sent)


class TransferInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    code:str=Field(min_length=40,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')


@router.post('/account/transfer')
def redeem_transfer(data:TransferInput,request:Request,response:Response,db:Session=Depends(get_db)):
    same_origin(request);private(response);limit(request,db,'support-code',12)
    who=billing.identity(db,request.cookies.get(DEVICE_COOKIE),touch=False)
    if who and who['ad_free']:
        raise HTTPException(409,'Cet appareil possède déjà un achat actif.')
    code_hash=billing.digest(data.code)
    found=db.scalar(select(SupportTicket).where(SupportTicket.code_hash==code_hash,SupportTicket.livemode==settings()['livemode']))
    if not found or not found.purchase_id:
        raise HTTPException(400,'Code invalide, expiré ou déjà utilisé.')
    order=db.scalar(select(Purchase).where(Purchase.id==found.purchase_id).with_for_update())
    ticket=db.scalar(select(SupportTicket).where(SupportTicket.id==found.id).with_for_update().execution_options(populate_existing=True))
    if (not order or order.status!='paid' or order.livemode!=settings()['livemode'] or
            ticket.status!='issued' or ticket.code_hash!=code_hash or not ticket.expires_at or
            utc(ticket.expires_at)<=billing.now()):
        raise HTTPException(400,'Code invalide, expiré ou déjà utilisé.')
    label=billing.device_label(request.headers.get('user-agent',''))
    if order.single_device:
        raw,device=billing.activate_single(db,order,label,secrets.token_urlsafe(32),transfer=True)
    else:
        raw,device=billing.activate_device(db,order.user_id,label,replace_device_id=ticket.legacy_device_id)
        order.activation_consumed_at=order.activation_consumed_at or billing.now()
    ticket.status='used';ticket.used_at=billing.now();ticket.code_hash=None
    device_id=device.id;db.commit()
    cookie(response,DEVICE_COOKIE,raw,365*86400)
    return dict(ad_free=True,device_id=device_id)
