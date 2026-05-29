from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CategoryConfig(BaseModel):
    id: int
    name: str
    color: str = "blue"
    square_min: float | None = None
    square_max: float | None = None
    exclude_keywords: list[str] = Field(default_factory=list)
    exclude_building_types: list[str] = Field(default_factory=list)


class RegionConfig(BaseModel):
    cities: list[str]
    center_coords: list[float] = Field(default_factory=list)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Realty Monitoring API"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_reload: bool = False

    # Token for protecting API routes.
    api_auth_token: str = "change-me"

    api_user: str = ""
    api_token: str = ""
    api_url: str = "https://ads-api.ru/main/api"
    limit: int = 100
    request_delay_seconds: int = 7
    retry_429_delay_seconds: int = 10
    search_settings_path: str = "data/search_settings.json"

    fetch_for_yesterday: bool = True
    nedvigimost_type: int | None = 1

    categories: list[CategoryConfig] = Field(
        default_factory=lambda: [
            CategoryConfig(
                id=7,
                name="Коммерческая недвижимость",
                color="red",
                square_min=60,
                square_max=250,
                exclude_keywords=["ппа", "переуступка", "готовый арендный бизнес"],
                exclude_building_types=["Складское помещение"],
            ),
        ]
    )

    regions_config: dict[str, RegionConfig] = Field(
        default_factory=lambda: {
            "Санкт-Петербург": RegionConfig(
                cities=["Санкт-Петербург", "Ленинградская область"],
                center_coords=[59.9386, 30.3141],
            ),
            "Москва": RegionConfig(
                cities=["Москва", "Московская область"],
                center_coords=[55.7558, 37.6176],
            ),
        }
    )

    schedule_times: list[str] = Field(default_factory=lambda: ["08:30"])
    default_schedule_weekdays: list[str] = Field(
        default_factory=lambda: ["mon", "tue", "wed", "thu", "fri"]
    )
    scheduler_timezone: str = "Europe/Moscow"

    smtp_server: str = "smtp.yandex.ru"
    smtp_port: int = 587
    email_sender: str = ""
    email_password: str = ""
    recipient_email: str = ""

    reports_dir: str = "reports"
    db_path: str = "data/realty.db"

    ollama_enabled: bool = False
    ollama_chat_url: str = "http://localhost:11434/api/chat"
    ollama_api_key: str = ""
    ollama_model: str = "gemma4:31b-cloud"
    ollama_timeout_seconds: int = 300
    ollama_max_retries: int = 4
    ollama_retry_base_delay_seconds: int = 5
    ollama_keep_alive: str = "15m"

    torgi_enabled: bool = False
    torgi_api_base_url: str = "https://torgi.gov.ru/new/api/public/lotcards"
    torgi_region_codes: str = "79,78"
    torgi_page_size: int = 100
    torgi_request_timeout_seconds: int = 30
    torgi_page_delay_seconds: int = 2
    torgi_retry_base_delay_seconds: int = 2
    torgi_max_page_retries: int = 5
    torgi_empty_result_retry_rounds: int = 3
    torgi_empty_result_retry_delay_seconds: int = 10
    torgi_schedule_times: list[str] = Field(default_factory=list)
    torgi_scheduler_timezone: str = "Europe/Moscow"

    @property
    def region_centers(self) -> dict[str, list[float]]:
        return {name: cfg.center_coords for name, cfg in self.regions_config.items()}

    def category_dicts(self) -> list[dict[str, Any]]:
        return [category.model_dump() for category in self.categories]


@lru_cache
def get_settings() -> Settings:
    return Settings()
