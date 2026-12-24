"""Service groups for the map filters, based on the government service labels."""
import json
import re
from unicodedata import normalize

SERVICE_GROUPS = {
    "lavage": {"lavage"},
    "gonflage": {"gonflage"},
    "boutique": {"boutique"},
    "restauration": {"restauration"},
    "toilettes": {"toilettes", "sanitaires"},
    "douches": {"douches", "douche"},
}


def has_service(value, group):
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            value = json.loads(value)
        except ValueError:
            return False
    if isinstance(value, dict):
        value = value.get("service")
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return False
    words = SERVICE_GROUPS[group]
    for label in value:
        if not isinstance(label, str):
            continue
        plain = normalize("NFKD", label.casefold()).encode("ascii", "ignore").decode()
        if words.intersection(re.findall(r"[a-z]+", plain)):
            return True
    return False
