from __future__ import annotations

from fastapi import APIRouter, Depends

import database as db
from api.deps import require_api_token
from scheduler import scheduler


router = APIRouter(prefix="/health", tags=["health"], dependencies=[Depends(require_api_token)])


@router.get("")
def health_check() -> dict:
    return {
        "status": "ok",
        "scheduler_running": scheduler.running,
        "jobs_count": len(scheduler.get_jobs()) if scheduler.running else 0,
        "database_initialized": db.engine is not None,
    }
