"""Export only aggregate V1 statistics, with no visitor IDs or locations."""
import argparse
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def summarize(source):
    with sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True) as db:
        events, visitors, first, last = db.execute(
            "SELECT count(*), count(distinct user_id), min(timestamp), max(timestamp) FROM interactions"
        ).fetchone()
        counts = dict(db.execute("SELECT type, count(*) FROM interactions GROUP BY type"))
    if not first or not last:
        raise ValueError("Aucune statistique historique à exporter.")
    def paris_day(raw):
        at = datetime.fromisoformat(raw)
        if not at.tzinfo:
            at = at.replace(tzinfo=timezone.utc)
        return at.astimezone(ZoneInfo("Europe/Paris")).date().isoformat()
    return dict(schema=1, events=events, visitors=visitors, first_day=paris_day(first),
                last_day=paris_day(last), pageviews=counts.get("pageview", 0),
                station_clicks=counts.get("stationClick", 0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("output")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output == Path(args.source).resolve():
        raise SystemExit("Le fichier de sortie ne doit pas être la base source.")
    # Exclusive creation: never overwrite an existing report or database.
    result = summarize(args.source)
    with output.open("x", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False)
    print("Résumé agrégé exporté, base source intacte.")
