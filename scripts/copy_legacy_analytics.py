"""Copy existing local analytics once into an empty dedicated PostgreSQL table.

Keeps the SQLite file untouched and refuses to overwrite existing analytics.
"""
import json
from pathlib import Path
import sqlite3
import sys
from datetime import datetime
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select, func, text
from db import engine
from models import Interaction

with sqlite3.connect(Path('fuel.db').resolve().as_uri() + '?mode=ro', uri=True) as source:
    source.row_factory = sqlite3.Row
    rows = [dict(row) for row in source.execute('SELECT * FROM interactions')]
for row in rows:
    row['data'] = json.loads(row['data']) if row['data'] else None
    row['timestamp'] = datetime.fromisoformat(row['timestamp']) if row['timestamp'] else None
with engine.begin() as conn:
    if conn.scalar(select(func.count()).select_from(Interaction)):
        raise SystemExit('Target analytics table is not empty; refusing to overwrite it.')
    if rows:
        conn.execute(Interaction.__table__.insert(), rows)
        conn.execute(text("SELECT setval(pg_get_serial_sequence('interactions','id'), (SELECT max(id) FROM interactions), true)"))
print(f'Copied {len(rows)} analytics records; SQLite source unchanged.')
