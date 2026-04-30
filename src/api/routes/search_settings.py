from __future__ import annotations

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, status

from api.deps import require_api_token
from scheduler import reload_scheduler
from search_settings_store import (
    SearchRuntimeConfig,
    add_active_weekday,
    add_exclude_keyword,
    add_recipient_email,
    add_schedule_time,
    load_search_settings,
    remove_active_weekday,
    remove_exclude_keyword,
    remove_recipient_email,
    remove_schedule_time,
    save_search_settings,
)


router = APIRouter(
    prefix="/settings/search",
    tags=["search-settings"],
    dependencies=[Depends(require_api_token)],
)


@router.get("")
def get_search_settings() -> dict:
    config = load_search_settings()
    return config.model_dump(mode="json")


@router.put("")
def update_search_settings(payload: SearchRuntimeConfig) -> dict:
    config = save_search_settings(payload)
    reload_scheduler()
    return {
        "updated": True,
        "settings": config.model_dump(mode="json"),
    }


class AddKeywordPayload(BaseModel):
    keyword: str = Field(min_length=1)


@router.post("/categories/{category_id}/exclude-keywords")
def add_keyword(category_id: int, payload: AddKeywordPayload) -> dict:
    try:
        config = add_exclude_keyword(category_id=category_id, keyword=payload.keyword.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {"updated": True, "settings": config.model_dump(mode="json")}


@router.delete("/categories/{category_id}/exclude-keywords/{keyword}")
def remove_keyword(category_id: int, keyword: str) -> dict:
    try:
        config = remove_exclude_keyword(category_id=category_id, keyword=keyword.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {"updated": True, "settings": config.model_dump(mode="json")}


class SchedulePayload(BaseModel):
    run_time: str = Field(min_length=5, max_length=5)


class RecipientPayload(BaseModel):
    recipient_email: str = Field(min_length=5)


class WeekdayPayload(BaseModel):
    weekday: str = Field(min_length=3, max_length=3)


@router.post("/schedule-times")
def add_schedule(payload: SchedulePayload) -> dict:
    config = add_schedule_time(payload.run_time)
    reload_scheduler()
    return {"updated": True, "settings": config.model_dump(mode="json")}


@router.delete("/schedule-times/{run_time}")
def delete_schedule(run_time: str) -> dict:
    try:
        config = remove_schedule_time(run_time)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    reload_scheduler()
    return {"updated": True, "settings": config.model_dump(mode="json")}


@router.post("/recipients")
def add_recipient(payload: RecipientPayload) -> dict:
    config = add_recipient_email(payload.recipient_email)
    return {"updated": True, "settings": config.model_dump(mode="json")}


@router.delete("/recipients/{recipient_email}")
def delete_recipient(recipient_email: str) -> dict:
    try:
        config = remove_recipient_email(recipient_email)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {"updated": True, "settings": config.model_dump(mode="json")}


@router.post("/weekdays")
def add_weekday(payload: WeekdayPayload) -> dict:
    try:
        config = add_active_weekday(payload.weekday)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    reload_scheduler()
    return {"updated": True, "settings": config.model_dump(mode="json")}


@router.delete("/weekdays/{weekday}")
def delete_weekday(weekday: str) -> dict:
    try:
        config = remove_active_weekday(weekday)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    reload_scheduler()
    return {"updated": True, "settings": config.model_dump(mode="json")}
