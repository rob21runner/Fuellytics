"""Resolve the administrator's database override or the existing environment campaign."""
from urllib.parse import urlsplit
import re
from sqlalchemy.exc import SQLAlchemyError
from monetization import campaign as environment_campaign
from advertising_models import AdCampaign

LOCAL_IMAGE = re.compile(r"/static/ads/[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)*\.(?:png|jpe?g|webp|gif)", re.I)


def valid_target(value):
    if not value or len(value) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in value) or "\\" in value:
        return False
    try:
        parts = urlsplit(value)
        # Disallow userinfo, malformed ports and ambiguous host spellings.
        return (parts.scheme == "https" and bool(parts.hostname) and
                parts.username is None and parts.password is None and
                parts.port in (None, 443) and "%" not in parts.netloc)
    except ValueError:
        return False


def valid_local_image(value):
    return not value or (len(value) <= 512 and ".." not in value and LOCAL_IMAGE.fullmatch(value) is not None)


def campaign(db):
    try:
        row = db.get(AdCampaign, 1)
    except SQLAlchemyError:
        # Every public caller uses a read session. A pending migration or DB
        # error must hide ads rather than break the map or activate an env ad.
        db.rollback()
        return None
    if row is None:
        return environment_campaign()
    if not row.enabled or not row.title or not valid_target(row.url) or not valid_local_image(row.local_image):
        return None
    image = "/ads/creative/" + row.image_key if row.image_key else row.local_image
    return dict(title=row.title, text=row.body, url=row.url, image=image or None)
