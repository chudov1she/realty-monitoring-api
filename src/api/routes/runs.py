from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException

import database as db
from api.deps import require_api_token


router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_token)])


@router.get("/latest")
def get_latest_run() -> dict:
    session = next(db.get_db())
    try:
        run = session.query(db.RunHistory).order_by(db.RunHistory.id.desc()).first()
        if not run:
            raise HTTPException(status_code=404, detail="Run history is empty")
        return _serialize_run(run)
    finally:
        session.close()


@router.get("")
def list_runs(limit: int = 20, offset: int = 0) -> dict:
    session = next(db.get_db())
    try:
        total = session.query(db.RunHistory).count()
        rows = (
            session.query(db.RunHistory)
            .order_by(db.RunHistory.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": [_serialize_run(row) for row in rows],
        }
    finally:
        session.close()


@router.get("/{run_id}")
def get_run_details(run_id: int) -> dict:
    session = next(db.get_db())
    try:
        run = session.query(db.RunHistory).filter_by(id=run_id).first()
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return _serialize_run(run)
    finally:
        session.close()


def _serialize_run(run: db.RunHistory) -> dict:
    details = []
    if run.details_json:
        try:
            details = json.loads(run.details_json)
        except json.JSONDecodeError:
            details = []
    return {
        "id": run.id,
        "status": run.status,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "total_ads": run.total_ads,
        "total_filtered_ads": run.total_filtered_ads,
        "total_new_listings": run.total_new_listings,
        "reports_generated": run.reports_generated,
        "emails_sent": run.emails_sent,
        "error_message": run.error_message,
        "details": details,
    }
