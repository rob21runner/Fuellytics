"""Explicit manual placement, never enabled by an absent configuration."""
import os
import re
from html import escape
from sqlalchemy.exc import SQLAlchemyError
from advertising_models import AdSenseSettings
from monetization import DEVICE_COOKIE, public_url
from public_pages import indexing_enabled
import billing

PUBLISHER = re.compile(r"ca-pub-[0-9]{16}")
SLOT = re.compile(r"[0-9]{1,20}")
PUBLISHER_DEFAULT = "ca-pub-5425165635611383"
PLACEMENTS = {"station": "station_slot", "city": "city_slot"}


def permitted_environment():
    # Separate emergency stop / staging lock. No production requests after
    # a clone on a different host even if DB configuration is copied.
    return (os.getenv("ADSENSE_ENABLED", "").lower() == "true"
            and public_url() == "https://fuellytics.robcorp.net"
            and indexing_enabled())


def settings(db):
    row = db.get(AdSenseSettings, 1)
    if row is None:
        return dict(enabled=False, publisher=PUBLISHER_DEFAULT,
                    station_slot="", city_slot="", approved=False, cmp_ready=False,
                    manual_only=False)
    return {name: getattr(row, name) for name in
            ("enabled", "publisher", "station_slot", "city_slot", "approved", "cmp_ready", "manual_only")}


def valid(data):
    return (PUBLISHER.fullmatch(data["publisher"]) is not None
            and all(not data[k] or SLOT.fullmatch(data[k]) for k in PLACEMENTS.values())
            and not (data["station_slot"] and data["station_slot"] == data["city_slot"]))


def ready(data):
    return (valid(data) and data["enabled"] and data["approved"] and data["cmp_ready"]
            and data["manual_only"] and any(data[k] for k in PLACEMENTS.values()))


def eligible(request, db, placement):
    if (placement not in PLACEMENTS or not permitted_environment()
            or request.headers.get("Sec-GPC") == "1" or request.headers.get("DNT") == "1"):
        return None
    try:
        # Never interpret a billing DB failure as a free browser.
        who = billing.identity(db, request.cookies.get(DEVICE_COOKIE), touch=False)
        if who and who["ad_free"]:
            return None
        data = settings(db)
        slot = data[PLACEMENTS[placement]]
        if not ready(data) or not slot:
            return None
        return dict(publisher=data["publisher"], slot=slot)
    except SQLAlchemyError:
        db.rollback()
        return None


def placement_markup(request, db, placement):
    if not eligible(request, db, placement):
        return ""
    # No external URL, identifiers, ad tag or ins element in the HTML. A
    # private status request authorizes the loader immediately before use.
    return (f'<aside class="network-ad" data-network-ad="{escape(placement)}" aria-label="Publicité">'
            '<div class="network-ad-choice"><small>Publicité facultative</small>'
            '<button type="button" class="network-ad-start">Choisir mes publicités</button>'
            '<a href="/about#privacy">Confidentialité</a></div>'
            '<div class="network-ad-space"></div>'
            '<p class="network-ad-status" role="status"></p></aside>')


def add_assets(html):
    return html.replace("</head>", '<link rel="stylesheet" href="/static/css/adsense.css?v=1"></head>').replace(
        "</body>", '<script src="/static/js/adsense.js?v=1" defer></script></body>')
