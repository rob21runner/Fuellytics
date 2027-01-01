"""Region-level counts of previously consented station clicks, not visitor locations."""
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

from sqlalchemy import String, cast, func, select
from models import Interaction, Station


def normalize_region(value):
    ascii_value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_value.lower())


@lru_cache(maxsize=1)
def region_catalog():
    boundary = Path(__file__).resolve().parent / "static" / "regions.geojson"
    records = json.loads(boundary.read_text(encoding="utf-8"))["features"]
    names = {str(item["properties"]["code"]): item["properties"]["nom"] for item in records}
    aliases = {normalize_region(name): code for code, name in names.items()}
    aliases.update({normalize_region(code): code for code in names})
    aliases.update({"paca": "93", "provencealpescotedazur": "93"})
    return names, aliases


def summarize(db, start, end):
    # Match text safely even if old JSON contains malformed or missing IDs.
    station_id = cast(Interaction.data["stationId"].as_string(), String)
    rows = db.execute(select(Station.region, func.count(Interaction.id))
        .select_from(Interaction).outerjoin(Station, cast(Station.id, String) == station_id)
        .where(Interaction.type == "stationClick",
               Interaction.timestamp >= start.replace(tzinfo=None),
               Interaction.timestamp < end.replace(tzinfo=None))
        .group_by(Station.region)).all()
    names, aliases = region_catalog()
    counts = Counter()
    unmapped = 0
    for region, count in rows:
        code = aliases.get(normalize_region(region))
        if code is None:
            unmapped += count
        else:
            counts[code] += count
    return {"source": "consented_station_clicks", "total": sum(counts.values()) + unmapped,
            "unmapped": unmapped,
            "regions": [{"code": code, "name": names[code], "count": count}
                        for code, count in sorted(counts.items(), key=lambda item: (-item[1], names[item[0]]))]}
