"""Read-only smoke check of RobCore runtime grants and public API compatibility."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text, select, func
from fastapi.testclient import TestClient
from db import engine
from models import Station, Prix, StationFuelCurrent, Rupture, Interaction
from main import app

with engine.connect() as conn:
    grants = conn.execute(text("SELECT has_schema_privilege(current_user,'public','CREATE'), rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user")).one()
    assert not any(grants), "Runtime must not have schema creation or elevated privileges"
    counts = {m.__tablename__: conn.scalar(select(func.count()).select_from(m)) for m in (Station, Prix, StationFuelCurrent, Rupture, Interaction)}
    station = conn.execute(select(Station.id, Station.latitude, Station.longitude).limit(1)).one()
# Do not enter application lifespan: existing optional status webhooks are outside this smoke test.
client = TestClient(app)
assert client.get('/health').json()['db'] == 'ok'
assert client.get('/stations/' + str(station.id) + '/history').status_code == 200
assert client.get('/stations/', params=dict(x_min=station.longitude-.01, x_max=station.longitude+.01,
    y_min=station.latitude-.01, y_max=station.latitude+.01, fuel='E10')).status_code == 200
for path in ('/', '/overview', '/about'):
    assert client.get(path).status_code == 200
from routes.admin import check_admin
app.dependency_overrides[check_admin] = lambda: 'local-verification'
assert client.get('/admin').status_code == 200
analytics = client.get('/api/admin/data', params={'from': '1970-01-01', 'to': '2100-01-01'})
assert analytics.status_code == 200 and len(analytics.json()) == counts['interactions']
print({'runtime_grants': 'least_privilege_verified', 'rows': counts, 'public_routes': 'ok'})
