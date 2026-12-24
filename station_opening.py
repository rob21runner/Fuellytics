"""Conservative pump opening status from official counter hours and 24h pumps."""
import json
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')
OVERSEAS_ZONES = {
    '971': ZoneInfo('America/Guadeloupe'), '972': ZoneInfo('America/Martinique'),
    '973': ZoneInfo('America/Cayenne'), '974': ZoneInfo('Indian/Reunion'),
    '975': ZoneInfo('America/Miquelon'), '976': ZoneInfo('Indian/Mayotte'),
    '977': ZoneInfo('America/St_Barthelemy'), '978': ZoneInfo('America/Marigot'),
}
DAYS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')


def station_timezone(postal_code):
    return OVERSEAS_ZONES.get(str(postal_code or '')[:3], PARIS)


def minute(value):
    match = re.fullmatch(r'(\d{1,2})[.:](\d{2})', str(value or '').strip())
    if not match:
        raise ValueError('Invalid opening time')
    hour, part = map(int, match.groups())
    if part > 59 or hour > 24 or (hour == 24 and part):
        raise ValueError('Invalid opening time')
    return hour * 60 + part


def day_ranges(hours, weekday):
    days = hours.get('jour', [])
    if isinstance(days, dict):
        days = [days]
    if not isinstance(days, list):
        return None
    matches = [d for d in days if isinstance(d, dict) and
               (str(d.get('@id', '')) == str(weekday + 1) or str(d.get('@nom', '')).casefold() == DAYS[weekday])]
    if len(matches) != 1:
        return None
    day = matches[0]
    if str(day.get('@ferme', '')) == '1':
        return []
    raw = day.get('horaire')
    raw = [raw] if isinstance(raw, dict) else raw
    if not isinstance(raw, list) or not raw:
        return None
    result = []
    try:
        for interval in raw:
            start, end = minute(interval.get('@ouverture')), minute(interval.get('@fermeture'))
            if start == end or start == 1440:
                return None
            result.append((start, end if end > start else end + 1440))
    except (AttributeError, ValueError):
        return None
    return result


def opening_status(station, now=None):
    now = now or datetime.now(timezone.utc)
    now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    hours = station.opening_hours
    if isinstance(hours, str):
        try:
            hours = json.loads(hours)
        except ValueError:
            hours = None
    hours = hours if isinstance(hours, dict) else {}
    state, label = 'unknown', 'Horaires inconnus'
    if station.automate_24_24 or str(hours.get('@automate-24-24', '')) == '1':
        state, label = 'open', 'Automate 24h/24'
    else:
        local = now.astimezone(station_timezone(getattr(station, 'cp', None)))
        today = day_ranges(hours, local.weekday())
        previous = day_ranges(hours, (local - timedelta(days=1)).weekday())
        current = local.hour * 60 + local.minute
        if any(start <= current < end for start, end in (today or [])) or any(
                end > 1440 and current < end - 1440 for _, end in (previous or [])):
            state, label = 'open', 'Ouverte selon les horaires'
        elif today is not None and previous is not None:
            state, label = 'closed', 'Fermée selon les horaires'
    return dict(opening_state=state, opening_label=label, opening_checked_at=now,
                opening_source='government_hours')
