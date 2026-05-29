"""
Фильтры для admin-панели.

Все фильтры хранятся внутри SearchRuntimeConfig в БД (ключ search_runtime_config).
Каждый PATCH-эндпоинт обновляет только свой блок, не затрагивая остальные поля.
После изменений планировщик перезагружается автоматически, где это необходимо.

Маршруты:
  GET  /api/settings/filters          — текущие фильтры (полная схема)
  PUT  /api/settings/filters          — заменить все фильтры разом
  PATCH /api/settings/filters/price   — ценовой диапазон
  PATCH /api/settings/filters/area/{category_id}   — площадь по категории
  PATCH /api/settings/filters/keywords/{category_id} — стоп-слова
  PATCH /api/settings/filters/ai      — AI-настройки
  PATCH /api/settings/filters/torgi   — торги
  PATCH /api/settings/filters/schedule — расписание
  PATCH /api/settings/filters/recipients — получатели
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.deps import require_api_token
from scheduler import reload_scheduler
from search_settings_store import (
    SearchRuntimeConfig,
    load_search_settings,
    save_search_settings,
)
from settings import CategoryConfig

router = APIRouter(
    prefix="/settings/filters",
    tags=["filters"],
    dependencies=[Depends(require_api_token)],
)


# ──────────────────────────────────────────────────────────────────────────────
# Вспомогательная функция
# ──────────────────────────────────────────────────────────────────────────────

def _get_category_or_404(config: SearchRuntimeConfig, category_id: int) -> CategoryConfig:
    for cat in config.categories:
        if cat.id == category_id:
            return cat
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Категория с id={category_id} не найдена",
    )


# ──────────────────────────────────────────────────────────────────────────────
# Вся конфигурация фильтров
# ──────────────────────────────────────────────────────────────────────────────

class FiltersResponse(BaseModel):
    price_min: float | None
    price_max: float | None
    ai_enabled: bool | None
    ai_min_score: int
    ai_system_prompt: str | None
    ai_user_prompt_template: str | None
    torgi_enabled: bool | None
    torgi_region_codes: str | None
    torgi_transaction_type: str
    torgi_ai_system_prompt: str | None
    torgi_ai_sale_prompt_template: str | None
    torgi_ai_rent_prompt_template: str | None
    schedule_times: list[str]
    active_weekdays: list[str]
    recipient_emails: list[str]
    categories: list[dict]


@router.get("", response_model=FiltersResponse, summary="Получить все фильтры")
def get_filters() -> FiltersResponse:
    config = load_search_settings()
    return FiltersResponse(
        price_min=config.price_min,
        price_max=config.price_max,
        ai_enabled=config.ai_enabled,
        ai_min_score=config.ai_min_score,
        ai_system_prompt=config.ai_system_prompt,
        ai_user_prompt_template=config.ai_user_prompt_template,
        torgi_enabled=config.torgi_enabled,
        torgi_region_codes=config.torgi_region_codes,
        torgi_transaction_type=config.torgi_transaction_type,
        torgi_ai_system_prompt=config.torgi_ai_system_prompt,
        torgi_ai_sale_prompt_template=config.torgi_ai_sale_prompt_template,
        torgi_ai_rent_prompt_template=config.torgi_ai_rent_prompt_template,
        schedule_times=config.schedule_times,
        active_weekdays=config.active_weekdays,
        recipient_emails=config.recipient_emails,
        categories=[c.model_dump() for c in config.categories],
    )


class FiltersUpdatePayload(BaseModel):
    price_min: float | None = None
    price_max: float | None = None
    ai_enabled: bool | None = None
    ai_min_score: int = Field(default=0, ge=0, le=10)
    ai_system_prompt: str | None = None
    ai_user_prompt_template: str | None = None
    torgi_enabled: bool | None = None
    torgi_region_codes: str | None = None
    torgi_transaction_type: Literal["all", "sale", "rent"] = "all"
    torgi_ai_system_prompt: str | None = None
    torgi_ai_sale_prompt_template: str | None = None
    torgi_ai_rent_prompt_template: str | None = None
    schedule_times: list[str] | None = None
    active_weekdays: list[str] | None = None
    recipient_emails: list[str] | None = None


@router.put("", summary="Заменить все фильтры")
def replace_filters(payload: FiltersUpdatePayload) -> dict:
    config = load_search_settings()
    config.price_min = payload.price_min
    config.price_max = payload.price_max
    config.ai_enabled = payload.ai_enabled
    config.ai_min_score = payload.ai_min_score
    config.ai_system_prompt = payload.ai_system_prompt
    config.ai_user_prompt_template = payload.ai_user_prompt_template
    config.torgi_enabled = payload.torgi_enabled
    config.torgi_region_codes = payload.torgi_region_codes
    config.torgi_transaction_type = payload.torgi_transaction_type
    config.torgi_ai_system_prompt = payload.torgi_ai_system_prompt
    config.torgi_ai_sale_prompt_template = payload.torgi_ai_sale_prompt_template
    config.torgi_ai_rent_prompt_template = payload.torgi_ai_rent_prompt_template
    if payload.schedule_times is not None:
        config.schedule_times = payload.schedule_times
    if payload.active_weekdays is not None:
        config.active_weekdays = payload.active_weekdays
    if payload.recipient_emails is not None:
        config.recipient_emails = payload.recipient_emails
    save_search_settings(config)
    reload_scheduler()
    return {"updated": True, "filters": config.model_dump(mode="json")}


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/price
# ──────────────────────────────────────────────────────────────────────────────

class PriceFilterPayload(BaseModel):
    price_min: float | None = Field(default=None, description="Мин. цена в рублях или null")
    price_max: float | None = Field(default=None, description="Макс. цена в рублях или null")


@router.patch("/price", summary="Ценовой диапазон объектов")
def patch_price(payload: PriceFilterPayload) -> dict:
    config = load_search_settings()
    config.price_min = payload.price_min
    config.price_max = payload.price_max
    save_search_settings(config)
    return {
        "updated": True,
        "price_min": config.price_min,
        "price_max": config.price_max,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/area/{category_id}
# ──────────────────────────────────────────────────────────────────────────────

class AreaFilterPayload(BaseModel):
    square_min: float | None = Field(default=None, description="Мин. площадь м² или null")
    square_max: float | None = Field(default=None, description="Макс. площадь м² или null")


@router.patch("/area/{category_id}", summary="Диапазон площади по категории")
def patch_area(category_id: int, payload: AreaFilterPayload) -> dict:
    config = load_search_settings()
    cat = _get_category_or_404(config, category_id)
    cat.square_min = payload.square_min
    cat.square_max = payload.square_max
    save_search_settings(config)
    return {
        "updated": True,
        "category_id": category_id,
        "square_min": cat.square_min,
        "square_max": cat.square_max,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/keywords/{category_id}
# ──────────────────────────────────────────────────────────────────────────────

class KeywordsFilterPayload(BaseModel):
    exclude_keywords: list[str] = Field(
        description="Полный список стоп-слов для категории (заменяет текущий)"
    )
    exclude_building_types: list[str] | None = Field(
        default=None,
        description="Типы зданий для исключения (заменяет текущий список, если передан)",
    )


@router.patch("/keywords/{category_id}", summary="Стоп-слова и типы зданий по категории")
def patch_keywords(category_id: int, payload: KeywordsFilterPayload) -> dict:
    config = load_search_settings()
    cat = _get_category_or_404(config, category_id)
    cat.exclude_keywords = payload.exclude_keywords
    if payload.exclude_building_types is not None:
        cat.exclude_building_types = payload.exclude_building_types
    save_search_settings(config)
    return {
        "updated": True,
        "category_id": category_id,
        "exclude_keywords": cat.exclude_keywords,
        "exclude_building_types": cat.exclude_building_types,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/ai
# ──────────────────────────────────────────────────────────────────────────────

class AIFilterPayload(BaseModel):
    ai_enabled: bool | None = Field(
        default=None,
        description="true/false — включить AI-анализ; null = берётся из .env",
    )
    ai_min_score: int = Field(
        default=0,
        ge=0,
        le=10,
        description="Минимальный score для попадания в email-отчёт (0 = без фильтра)",
    )


@router.patch("/ai", summary="Настройки AI-анализа и фильтр по score")
def patch_ai(payload: AIFilterPayload) -> dict:
    config = load_search_settings()
    config.ai_enabled = payload.ai_enabled
    config.ai_min_score = payload.ai_min_score
    save_search_settings(config)
    return {
        "updated": True,
        "ai_enabled": config.ai_enabled,
        "ai_min_score": config.ai_min_score,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/torgi
# ──────────────────────────────────────────────────────────────────────────────

class TorgiFilterPayload(BaseModel):
    torgi_enabled: bool | None = Field(
        default=None,
        description="true/false — включить мониторинг торгов; null = из .env",
    )
    torgi_region_codes: str | None = Field(
        default=None,
        description="Коды регионов через запятую, например '79,78'. null = из .env",
    )
    torgi_transaction_type: Literal["all", "sale", "rent"] = Field(
        default="all",
        description="Тип сделки: all | sale | rent",
    )


@router.patch("/torgi", summary="Настройки мониторинга torgi.gov.ru")
def patch_torgi(payload: TorgiFilterPayload) -> dict:
    config = load_search_settings()
    config.torgi_enabled = payload.torgi_enabled
    config.torgi_region_codes = payload.torgi_region_codes
    config.torgi_transaction_type = payload.torgi_transaction_type
    save_search_settings(config)
    reload_scheduler()
    return {
        "updated": True,
        "torgi_enabled": config.torgi_enabled,
        "torgi_region_codes": config.torgi_region_codes,
        "torgi_transaction_type": config.torgi_transaction_type,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/ai-prompts
# ──────────────────────────────────────────────────────────────────────────────

class AIPromptsPayload(BaseModel):
    ai_system_prompt: str | None = Field(
        default=None,
        description="System prompt для AI ads. null = использовать встроенный prompt.",
    )
    ai_user_prompt_template: str | None = Field(
        default=None,
        description="User prompt template для AI ads. null = встроенный template.",
    )
    torgi_ai_system_prompt: str | None = Field(
        default=None,
        description="System prompt для AI torgi. null = встроенный prompt.",
    )
    torgi_ai_sale_prompt_template: str | None = Field(
        default=None,
        description="Prompt template для torgi sale. null = встроенный template.",
    )
    torgi_ai_rent_prompt_template: str | None = Field(
        default=None,
        description="Prompt template для torgi rent. null = встроенный template.",
    )


@router.patch("/ai-prompts", summary="Промпты AI (ads + torgi)")
def patch_ai_prompts(payload: AIPromptsPayload) -> dict:
    config = load_search_settings()
    config.ai_system_prompt = payload.ai_system_prompt
    config.ai_user_prompt_template = payload.ai_user_prompt_template
    config.torgi_ai_system_prompt = payload.torgi_ai_system_prompt
    config.torgi_ai_sale_prompt_template = payload.torgi_ai_sale_prompt_template
    config.torgi_ai_rent_prompt_template = payload.torgi_ai_rent_prompt_template
    save_search_settings(config)
    return {
        "updated": True,
        "ai_system_prompt": config.ai_system_prompt,
        "ai_user_prompt_template": config.ai_user_prompt_template,
        "torgi_ai_system_prompt": config.torgi_ai_system_prompt,
        "torgi_ai_sale_prompt_template": config.torgi_ai_sale_prompt_template,
        "torgi_ai_rent_prompt_template": config.torgi_ai_rent_prompt_template,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/schedule
# ──────────────────────────────────────────────────────────────────────────────

class ScheduleFilterPayload(BaseModel):
    schedule_times: list[str] = Field(
        description="Список времён запуска в формате HH:MM, например ['08:00', '20:00']"
    )
    active_weekdays: list[str] = Field(
        description="Активные дни недели: mon/tue/wed/thu/fri/sat/sun"
    )


@router.patch("/schedule", summary="Расписание запусков мониторинга")
def patch_schedule(payload: ScheduleFilterPayload) -> dict:
    allowed = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
    bad = [d for d in payload.active_weekdays if d not in allowed]
    if bad:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Недопустимые дни недели: {bad}",
        )
    config = load_search_settings()
    config.schedule_times = payload.schedule_times
    config.active_weekdays = payload.active_weekdays
    save_search_settings(config)
    reload_scheduler()
    return {
        "updated": True,
        "schedule_times": config.schedule_times,
        "active_weekdays": config.active_weekdays,
    }


# ──────────────────────────────────────────────────────────────────────────────
# PATCH /filters/recipients
# ──────────────────────────────────────────────────────────────────────────────

class RecipientsFilterPayload(BaseModel):
    recipient_emails: list[str] = Field(
        description="Полный список email-получателей (заменяет текущий)"
    )


@router.patch("/recipients", summary="Список получателей email-отчётов")
def patch_recipients(payload: RecipientsFilterPayload) -> dict:
    invalid = [e for e in payload.recipient_emails if "@" not in e]
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Некорректные email-адреса: {invalid}",
        )
    config = load_search_settings()
    config.recipient_emails = payload.recipient_emails
    save_search_settings(config)
    return {
        "updated": True,
        "recipient_emails": config.recipient_emails,
    }


# ──────────────────────────────────────────────────────────────────────────────
# GET /filters/schema — описание всех фильтров для рендера admin UI
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/schema", summary="Схема фильтров для построения admin UI")
def get_schema() -> dict:
    """Возвращает мета-описание всех фильтров для динамического рендера в admin-панели."""
    return {
        "sections": [
            {
                "id": "price",
                "title": "Ценовой диапазон",
                "endpoint": "PATCH /api/settings/filters/price",
                "fields": [
                    {"key": "price_min", "type": "number", "label": "Цена от (руб.)", "nullable": True},
                    {"key": "price_max", "type": "number", "label": "Цена до (руб.)", "nullable": True},
                ],
            },
            {
                "id": "area",
                "title": "Площадь по категории",
                "endpoint": "PATCH /api/settings/filters/area/{category_id}",
                "fields": [
                    {"key": "square_min", "type": "number", "label": "Площадь от (м²)", "nullable": True},
                    {"key": "square_max", "type": "number", "label": "Площадь до (м²)", "nullable": True},
                ],
            },
            {
                "id": "keywords",
                "title": "Стоп-слова",
                "endpoint": "PATCH /api/settings/filters/keywords/{category_id}",
                "fields": [
                    {"key": "exclude_keywords", "type": "list[string]", "label": "Стоп-слова"},
                    {"key": "exclude_building_types", "type": "list[string]", "label": "Типы зданий исключить"},
                ],
            },
            {
                "id": "ai",
                "title": "AI-анализ",
                "endpoint": "PATCH /api/settings/filters/ai",
                "fields": [
                    {"key": "ai_enabled", "type": "boolean", "label": "Включить AI", "nullable": True},
                    {"key": "ai_min_score", "type": "integer", "label": "Минимальный AI score (0–10)", "min": 0, "max": 10},
                ],
            },
            {
                "id": "ai_prompts",
                "title": "AI-промпты",
                "endpoint": "PATCH /api/settings/filters/ai-prompts",
                "fields": [
                    {"key": "ai_system_prompt", "type": "text", "label": "System prompt (ads)", "nullable": True},
                    {"key": "ai_user_prompt_template", "type": "textarea", "label": "User prompt template (ads)", "nullable": True},
                    {"key": "torgi_ai_system_prompt", "type": "text", "label": "System prompt (torgi)", "nullable": True},
                    {"key": "torgi_ai_sale_prompt_template", "type": "textarea", "label": "Prompt template sale (torgi)", "nullable": True},
                    {"key": "torgi_ai_rent_prompt_template", "type": "textarea", "label": "Prompt template rent (torgi)", "nullable": True},
                ],
            },
            {
                "id": "torgi",
                "title": "Мониторинг торгов (torgi.gov.ru)",
                "endpoint": "PATCH /api/settings/filters/torgi",
                "fields": [
                    {"key": "torgi_enabled", "type": "boolean", "label": "Включить торги", "nullable": True},
                    {"key": "torgi_region_codes", "type": "string", "label": "Регионы (79=СПб filter, 78=Мск filter)", "nullable": True},
                    {"key": "torgi_transaction_type", "type": "enum", "label": "Тип сделки", "options": ["all", "sale", "rent"]},
                ],
            },
            {
                "id": "schedule",
                "title": "Расписание запусков",
                "endpoint": "PATCH /api/settings/filters/schedule",
                "fields": [
                    {"key": "schedule_times", "type": "list[string]", "label": "Время запуска (HH:MM)"},
                    {"key": "active_weekdays", "type": "list[enum]", "label": "Дни недели", "options": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]},
                ],
            },
            {
                "id": "recipients",
                "title": "Получатели",
                "endpoint": "PATCH /api/settings/filters/recipients",
                "fields": [
                    {"key": "recipient_emails", "type": "list[email]", "label": "Email-адреса"},
                ],
            },
        ]
    }
