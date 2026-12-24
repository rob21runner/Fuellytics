"""Shared map links for public station addresses and city centres."""
from math import isfinite
from urllib.parse import urlencode


def map_url(fuel, lat=None, lon=None, station_id=None):
    params = {"fuel": fuel}
    if lat is not None and lon is not None:
        params.update(lat=f"{lat:.6f}", lon=f"{lon:.6f}")
        if station_id is not None:
            params["station"] = station_id
    return "/#" + urlencode(params)


def usable_location(lat, lon):
    return (lat is not None and lon is not None and isfinite(lat) and isfinite(lon) and
            -85 <= lat <= 85 and -180 <= lon <= 180)
