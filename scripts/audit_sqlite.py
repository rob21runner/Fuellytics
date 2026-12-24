"""Read-only legacy schema and row counts; no personal records are printed."""
import json
from pathlib import Path
import sqlite3

with sqlite3.connect(Path('fuel.db').resolve().as_uri() + '?mode=ro', uri=True) as conn:
    tables = ('stations', 'prix', 'ruptures', 'interactions')
    result = {name: {'rows': conn.execute('SELECT count(*) FROM ' + name).fetchone()[0],
                     'columns': [row[1] for row in conn.execute('PRAGMA table_info(' + name + ')')]}
              for name in tables}
Path('benchmarks/sqlite-audit.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
