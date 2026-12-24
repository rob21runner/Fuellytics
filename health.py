import os
from datetime import datetime, timezone
from sqlalchemy import select, func, text
from fastapi.responses import JSONResponse
from models import SyncRun


def database_health(engine):
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            last = conn.scalar(select(func.max(SyncRun.finished_at)).where(SyncRun.status == "success"))
        age = (datetime.now(timezone.utc) - last.replace(tzinfo=timezone.utc)).total_seconds() if last else None
        stale = age is None or age > int(os.getenv("SYNC_STALE_SECONDS", "3600"))
        return {"status": "degraded" if stale else "ok", "db": "ok", "last_successful_sync_age_seconds": age, "stale": stale}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unavailable", "db": "unavailable"})
