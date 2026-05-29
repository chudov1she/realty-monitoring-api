from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

import database as db
from api.deps import require_api_token
from services.torgi_run_service import run_torgi_job

router = APIRouter(
    prefix="/torgi/runs",
    tags=["torgi-runs"],
    dependencies=[Depends(require_api_token)],
)

_executor = ThreadPoolExecutor(max_workers=1)


@router.post("/trigger")
def trigger_torgi_run(background_tasks: BackgroundTasks) -> dict:
    """Запускает сбор торгов в фоне и возвращает сразу."""
    background_tasks.add_task(run_torgi_job)
    return {"triggered": True, "message": "Сбор торгов запущен в фоне."}


@router.get("")
def list_torgi_runs(limit: int = 20, offset: int = 0) -> dict:
    session = next(db.get_db())
    try:
        total = session.query(db.TorgiRunHistory).count()
        rows = (
            session.query(db.TorgiRunHistory)
            .order_by(db.TorgiRunHistory.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": [_serialize(row) for row in rows],
        }
    finally:
        session.close()


@router.get("/latest")
def get_latest_torgi_run() -> dict:
    session = next(db.get_db())
    try:
        run = session.query(db.TorgiRunHistory).order_by(db.TorgiRunHistory.id.desc()).first()
        if not run:
            raise HTTPException(status_code=404, detail="Торги: история пуста")
        return _serialize(run)
    finally:
        session.close()


@router.get("/{run_id}")
def get_torgi_run(run_id: int) -> dict:
    session = next(db.get_db())
    try:
        run = session.query(db.TorgiRunHistory).filter_by(id=run_id).first()
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return _serialize(run)
    finally:
        session.close()


def _serialize(run: db.TorgiRunHistory) -> dict:
    details = {}
    if run.details_json:
        try:
            details = json.loads(run.details_json)
        except json.JSONDecodeError:
            pass
    return {
        "id": run.id,
        "status": run.status,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "total_lots": run.total_lots,
        "new_lots": run.new_lots,
        "emails_sent": run.emails_sent,
        "error_message": run.error_message,
        "details": details,
    }
