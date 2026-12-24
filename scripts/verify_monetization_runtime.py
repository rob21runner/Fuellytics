"""Read-only check of the existing RobCore application's new tables and grants."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
from db import engine

tables=['user_account','entitlement','device','purchase','magic_link','payment_event','refunded_payment','sensitive_rate']
with engine.connect() as connection:
    revision=connection.scalar(text('SELECT version_num FROM alembic_version'))
    migrations = ScriptDirectory.from_config(Config("alembic.ini"))
    assert any(step.revision == '0004' for step in migrations.walk_revisions("base", revision))
    grants={name:connection.scalar(text('SELECT has_table_privilege(current_user,:table,\'SELECT,INSERT,UPDATE,DELETE\')'),{'table':name}) for name in tables}
    assert all(grants.values()),'Runtime grants are incomplete'
    stations=connection.scalar(text('SELECT count(*) FROM stations'))
report=dict(revision=revision,runtime_dml_grants=grants,station_count=stations)
(Path(__file__).resolve().parents[1]/'benchmarks/monetization-runtime.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
engine.dispose()
