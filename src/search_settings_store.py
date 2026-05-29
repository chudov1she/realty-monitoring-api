from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

import database as db
from settings import CategoryConfig, get_settings

SEARCH_SETTINGS_KEY = "search_runtime_config"


class SearchRuntimeConfig(BaseModel):
    limit: int
    fetch_for_yesterday: bool
    nedvigimost_type: int | None
    categories: list[CategoryConfig] = Field(default_factory=list)
    schedule_times: list[str] = Field(default_factory=list)
    active_weekdays: list[str] = Field(
        default_factory=lambda: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    )
    recipient_emails: list[str] = Field(default_factory=list)

    # ── Ценовые фильтры ────────────────────────────────────────────────────
    price_min: float | None = Field(
        default=None, description="Минимальная цена объекта (руб.). None = без ограничений"
    )
    price_max: float | None = Field(
        default=None, description="Максимальная цена объекта (руб.). None = без ограничений"
    )

    # ── AI-фильтры ─────────────────────────────────────────────────────────
    ai_enabled: bool | None = Field(
        default=None,
        description="Включить AI-анализ. None = берётся из .env (OLLAMA_ENABLED)",
    )
    ai_min_score: int = Field(
        default=0,
        ge=0,
        le=10,
        description="Минимальный AI-score для включения в отчёт. 0 = не фильтровать",
    )
    ai_system_prompt: str | None = Field(
        default=None,
        description="Переопределение system prompt для AI анализа ads. None = встроенный prompt.",
    )
    ai_user_prompt_template: str | None = Field(
        default=None,
        description="Переопределение user prompt template для AI анализа ads. None = встроенный template.",
    )

    # ── Torgi-фильтры ──────────────────────────────────────────────────────
    torgi_enabled: bool | None = Field(
        default=None,
        description="Включить мониторинг torgi.gov.ru. None = берётся из .env (TORGI_ENABLED)",
    )
    torgi_region_codes: str | None = Field(
        default=None,
        description=(
            "Коды регионов через запятую "
            "(79=СПб фильтр UI/API, 78=Москва фильтр UI/API). None = из .env"
        ),
    )
    torgi_transaction_type: str = Field(
        default="all",
        description="Тип сделки торгов: 'all' | 'sale' | 'rent'",
    )
    torgi_ai_system_prompt: str | None = Field(
        default=None,
        description="Переопределение system prompt для AI анализа torgi. None = встроенный prompt.",
    )
    torgi_ai_sale_prompt_template: str | None = Field(
        default=None,
        description="Переопределение sale prompt template для AI анализа torgi.",
    )
    torgi_ai_rent_prompt_template: str | None = Field(
        default=None,
        description="Переопределение rent prompt template для AI анализа torgi.",
    )


def _default_config() -> SearchRuntimeConfig:
    settings = get_settings()
    recipients = [
        item.strip()
        for item in settings.recipient_email.split(",")
        if item and item.strip()
    ]
    return SearchRuntimeConfig(
        limit=settings.limit,
        fetch_for_yesterday=settings.fetch_for_yesterday,
        nedvigimost_type=settings.nedvigimost_type,
        categories=settings.categories,
        schedule_times=settings.schedule_times,
        active_weekdays=settings.default_schedule_weekdays,
        recipient_emails=recipients,
    )


def load_search_settings() -> SearchRuntimeConfig:
    db.init_db()
    session = next(db.get_db())
    try:
        row = session.query(db.AppSetting).filter_by(key=SEARCH_SETTINGS_KEY).first()
        if row:
            try:
                raw = json.loads(row.value_json)
                return SearchRuntimeConfig.model_validate(raw)
            except (json.JSONDecodeError, ValueError):
                pass

        config = _default_config()
        _save_search_settings_with_session(session, config)
        return config
    finally:
        session.close()


def save_search_settings(payload: dict[str, Any] | SearchRuntimeConfig) -> SearchRuntimeConfig:
    config = (
        payload
        if isinstance(payload, SearchRuntimeConfig)
        else SearchRuntimeConfig.model_validate(payload)
    )
    db.init_db()
    session = next(db.get_db())
    try:
        _save_search_settings_with_session(session, config)
    finally:
        session.close()
    return config


def add_city_to_region(region_name: str, city_name: str) -> SearchRuntimeConfig:
    raise ValueError("Regions and cities are fixed and not editable")


def remove_city_from_region(region_name: str, city_name: str) -> SearchRuntimeConfig:
    raise ValueError("Regions and cities are fixed and not editable")


def add_exclude_keyword(category_id: int, keyword: str) -> SearchRuntimeConfig:
    config = load_search_settings()
    for category in config.categories:
        if category.id == category_id:
            if keyword not in category.exclude_keywords:
                category.exclude_keywords.append(keyword)
            return save_search_settings(config)
    raise ValueError(f"Category with id={category_id} not found")


def remove_exclude_keyword(category_id: int, keyword: str) -> SearchRuntimeConfig:
    config = load_search_settings()
    for category in config.categories:
        if category.id == category_id:
            if keyword not in category.exclude_keywords:
                raise ValueError(
                    f"Keyword '{keyword}' not found in category with id={category_id}"
                )
            category.exclude_keywords = [
                item for item in category.exclude_keywords if item != keyword
            ]
            return save_search_settings(config)
    raise ValueError(f"Category with id={category_id} not found")


def add_schedule_time(run_time: str) -> SearchRuntimeConfig:
    config = load_search_settings()
    value = run_time.strip()
    if value not in config.schedule_times:
        config.schedule_times.append(value)
    return save_search_settings(config)


def remove_schedule_time(run_time: str) -> SearchRuntimeConfig:
    config = load_search_settings()
    value = run_time.strip()
    if value not in config.schedule_times:
        raise ValueError(f"Schedule time '{value}' not found")
    config.schedule_times = [item for item in config.schedule_times if item != value]
    return save_search_settings(config)


def add_active_weekday(weekday: str) -> SearchRuntimeConfig:
    allowed = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    value = weekday.strip().lower()
    if value not in set(allowed):
        raise ValueError(f"Weekday '{value}' is invalid")

    config = load_search_settings()
    if value not in config.active_weekdays:
        config.active_weekdays.append(value)
    config.active_weekdays = [day for day in allowed if day in config.active_weekdays]
    return save_search_settings(config)


def remove_active_weekday(weekday: str) -> SearchRuntimeConfig:
    value = weekday.strip().lower()
    config = load_search_settings()
    if value not in config.active_weekdays:
        raise ValueError(f"Weekday '{value}' not found")
    config.active_weekdays = [day for day in config.active_weekdays if day != value]
    return save_search_settings(config)


def add_recipient_email(recipient_email: str) -> SearchRuntimeConfig:
    config = load_search_settings()
    value = recipient_email.strip()
    if value not in config.recipient_emails:
        config.recipient_emails.append(value)
    return save_search_settings(config)


def remove_recipient_email(recipient_email: str) -> SearchRuntimeConfig:
    config = load_search_settings()
    value = recipient_email.strip()
    if value not in config.recipient_emails:
        raise ValueError(f"Recipient '{value}' not found")
    config.recipient_emails = [item for item in config.recipient_emails if item != value]
    return save_search_settings(config)


def _save_search_settings_with_session(session, config: SearchRuntimeConfig) -> None:
    payload_json = json.dumps(config.model_dump(mode="json"), ensure_ascii=False)
    row = session.query(db.AppSetting).filter_by(key=SEARCH_SETTINGS_KEY).first()
    if row is None:
        row = db.AppSetting(key=SEARCH_SETTINGS_KEY, value_json=payload_json)
        session.add(row)
    else:
        row.value_json = payload_json
        row.updated_at = datetime.now().isoformat()
    session.commit()
