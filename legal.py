"""Public merchant information. Only explicitly configured public data is rendered."""
import os
from html import escape
from urllib.parse import urlsplit

VERSION = "2027-01-01"
FIELDS = {
    "LEGAL_PUBLISHER": "Éditeur et forme juridique",
    "LEGAL_REGISTRATION": "SIRET et immatriculation",
    "LEGAL_ADDRESS": "Adresse professionnelle",
    "LEGAL_DIRECTOR": "Directeur de publication",
    "LEGAL_CONTACT_EMAIL": "E-mail de contact",
    "LEGAL_CONTACT_PHONE": "Téléphone",
    "LEGAL_HOST": "Hébergeur (nom, adresse, téléphone)",
    "LEGAL_VAT": "TVA et régime applicable",
    "LEGAL_MEDIATOR": "Médiateur de la consommation",
    "LEGAL_MEDIATOR_ADDRESS": "Adresse du médiateur",
    "LEGAL_MEDIATOR_URL": "Site du médiateur",
    "LEGAL_RETENTION": "Durées de conservation et obligations",
    "LEGAL_TRANSFERS": "Transferts hors EEE et garanties",
}

def values():
    return {key: os.getenv(key, "").strip() for key in FIELDS}

def missing():
    data = values()
    absent = [key for key, val in data.items() if not val]
    try:
        if data["LEGAL_MEDIATOR_URL"] and urlsplit(data["LEGAL_MEDIATOR_URL"]).scheme != "https":
            absent.append("LEGAL_MEDIATOR_URL")
    except ValueError:
        absent.append("LEGAL_MEDIATOR_URL")
    if data["LEGAL_CONTACT_EMAIL"] and "@" not in data["LEGAL_CONTACT_EMAIL"]:
        absent.append("LEGAL_CONTACT_EMAIL")
    if os.getenv("LEGAL_REVIEWED_VERSION") != VERSION:
        absent.append("LEGAL_REVIEWED_VERSION")
    return absent

def ready():
    return not missing()

def info(*keys):
    data = values()
    rows = []
    for key in keys:
        val = data[key]
        if val:
            rows.append(f"<dt>{escape(FIELDS[key])}</dt><dd>{escape(val)}</dd>")
    return "<dl>" + "".join(rows) + "</dl>" if rows else ""

def contact():
    return info("LEGAL_PUBLISHER", "LEGAL_ADDRESS", "LEGAL_CONTACT_EMAIL", "LEGAL_CONTACT_PHONE")

def footer():
    return ('<nav class="legal-links" aria-label="Informations légales">'
            '<a href="/mentions-legales">Mentions légales</a> · '
            '<a href="/confidentialite">Confidentialité</a> · '
            '<a href="/cgu">CGU</a> · <a href="/cgv">CGV</a> · '
            '<a href="/retractation">Se rétracter</a></nav>')
