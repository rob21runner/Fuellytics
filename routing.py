"""Routing metadata and legacy estimates. Road requests run only on the device."""
import math


def direct_km(lat1, lon1, lat2, lon2):
    a, b = math.radians(lat1), math.radians(lat2)
    h = math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(math.radians(lon2-lon1)/2)**2
    return 6371*2*math.asin(min(1, math.sqrt(h)))


def config():
    return {'enabled': True, 'provider': 'osrm', 'host': 'routing.openstreetmap.de',
            'providers': ['osrm', 'ign'],
            'self_hosted': False, 'client_side': True, 'max_stations': 5}


def round_trips(origin, stations, consent=False):
    """Legacy /trips/compare never forwards a departure to another server."""
    fallback = {s['id']: {'round_trip_km': 2*s['direct_km'], 'duration_minutes': None} for s in stations}
    return fallback, 'straight_line', None
