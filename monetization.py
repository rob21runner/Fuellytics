"""Monetization configuration and consent; no third-party advertising scripts."""
import base64
import json
import os
import time
from urllib.parse import urlsplit

CONSENT_COOKIE = 'fuellytics_privacy'
CONSENT_SECONDS = 180 * 86400
DEVICE_COOKIE = 'fuellytics_device'
PROFILE_COOKIE = 'fuellytics_profile'
CHECKOUT_COOKIE = 'fuellytics_checkout'


def public_url():
    return os.getenv('PUBLIC_BASE_URL', 'http://127.0.0.1:8010').rstrip('/')


def stripe_key_matches_mode(key, live):
    prefixes = ('sk_live_', 'rk_live_') if live else ('sk_test_', 'rk_test_')
    return isinstance(key, str) and any(key.startswith(prefix) and len(key)>len(prefix) for prefix in prefixes)


def purchase_offer_enabled():
    return os.getenv('PUBLIC_PURCHASE_OFFER_ENABLED','true').strip().lower() == 'true'


def settings():
    mode = os.getenv('PAYMENTS_MODE', 'test')
    key = os.getenv('STRIPE_SECRET_KEY', '')
    try:origin = urlsplit(public_url())
    except ValueError:origin = urlsplit('')
    valid_origin = origin.scheme in ('http','https') and bool(origin.hostname) and not origin.username and not origin.query and not origin.fragment and origin.path == ''
    live = mode == 'live'
    ready = (valid_origin and len(os.getenv('APP_SECRET', '')) >= 32 and mode in ('test','live')
             and stripe_key_matches_mode(key, live) and os.getenv('STRIPE_WEBHOOK_SECRET','').startswith('whsec_'))
    if live:
        from legal import ready as legal_ready
        ready = ready and origin.scheme == 'https' and os.getenv('LIVE_PAYMENTS_ENABLED') == 'true' and legal_ready() and mail_ready()
    return dict(mode=mode, ready=bool(ready and purchase_offer_enabled()), livemode=live)


def mail_ready():
    return bool(os.getenv('SMTP_HOST') and os.getenv('MAIL_FROM') and len(os.getenv('APP_SECRET', '')) >= 32)


def campaign():
    if os.getenv('ADS_ENABLED', '').lower() != 'true':
        return None
    title = os.getenv('AD_TITLE', '').strip()[:100]
    body = os.getenv('AD_TEXT', '').strip()[:180]
    target = os.getenv('AD_URL', '')
    try:parsed = urlsplit(target)
    except ValueError:return None
    image = os.getenv('AD_IMAGE', '')
    if not title or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        return None
    if image and (not image.startswith('/static/ads/') or '..' in image or '?' in image or '#' in image):
        return None
    return dict(title=title, text=body, url=target, image=image or None)


def consent_value(analytics):
    raw = json.dumps(dict(v=1, analytics=analytics, at=int(time.time())), separators=(',',':')).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def analytics_preference(request):
    try:
        value = request.cookies.get(CONSENT_COOKIE, '')
        if len(value) > 256:
            return None
        data = json.loads(base64.urlsafe_b64decode(value + '=' * (-len(value)%4)))
        age = time.time() - data['at']
        if data['v'] == 1 and type(data['analytics']) is bool and 0 <= age <= CONSENT_SECONDS:
            return data['analytics']
        return None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def analytics_allowed(request):
    return analytics_preference(request) is True
