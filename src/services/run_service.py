from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import requests
from sqlalchemy.orm import Session

import database as db
from email_sender import send_email_with_reports, send_no_new_listings_email
from excel_generator import _clean_reports_directory, create_excel_report
from map_generator import create_map_report
from search_settings_store import SearchRuntimeConfig, load_search_settings
from settings import CategoryConfig, RegionConfig, get_settings


@dataclass
class RegionRunStats:
    region_name: str
    ads_total: int = 0
    ads_filtered: int = 0
    new_listings: int = 0
    reports_generated: bool = False
    email_sent: bool = False
    error: str | None = None


def _fetch_and_filter_ads_by_category(
    city_name: str | None,
    category_config: CategoryConfig,
    runtime_config: SearchRuntimeConfig,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    settings = get_settings()
    params: dict[str, Any] = {
        "user": settings.api_user,
        "token": settings.api_token,
        "limit": runtime_config.limit,
        "category_id": category_config.id,
    }

    if runtime_config.fetch_for_yesterday:
        yesterday = datetime.now() - timedelta(days=1)
        params["date1"] = yesterday.strftime("%Y-%m-%d 00:00:00")
        params["date2"] = yesterday.strftime("%Y-%m-%d 23:59:59")

    if city_name:
        params["city"] = city_name
    if runtime_config.nedvigimost_type is not None:
        params["nedvigimost_type"] = runtime_config.nedvigimost_type
    if category_config.square_min is not None and category_config.id != 5:
        params["param[7446]"] = category_config.square_min
    if category_config.square_max is not None and category_config.id != 5:
        params["param[7486]"] = category_config.square_max

    time.sleep(settings.request_delay_seconds)
    try:
        response = requests.get(settings.api_url, params=params, timeout=30)
        if response.status_code == 429:
            time.sleep(settings.retry_429_delay_seconds)
            response = requests.get(settings.api_url, params=params, timeout=30)
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        print(f"API request failed for category={category_config.name}: {exc}")
        return [], []
    except ValueError as exc:
        print(f"API JSON parse failed for category={category_config.name}: {exc}")
        return [], []

    if payload.get("error"):
        print(f"API returned error: {payload.get('error')}")
        return [], []

    all_ads_data = payload.get("data", []) or []
    filtered_ads: list[dict[str, Any]] = []

    for ad in all_ads_data:
        building_type = ad.get("params", {}).get("Вид объекта")
        if building_type and any(
            value in building_type for value in category_config.exclude_building_types
        ):
            continue

        full_text = f"{ad.get('title', '').lower()} {ad.get('description', '').lower()}"
        if any(keyword in full_text for keyword in category_config.exclude_keywords):
            continue

        address = ad.get("address")
        url = ad.get("url")
        if not address or not url:
            continue

        area_str = (
            ad.get("params", {}).get("Площадь")
            if category_config.id == 5
            else ad.get("params", {}).get("Общая площадь")
        )
        if area_str is None:
            continue

        try:
            area = float(str(area_str).replace(",", "."))
            price = float(ad.get("price", 0) or 0)
        except (TypeError, ValueError):
            continue

        images = ad.get("images", [])
        image_url = (
            images[0]["imgurl"]
            if images and isinstance(images, list) and images[0].get("imgurl")
            else ""
        )

        filtered_ads.append(
            {
                "address": address,
                "area": area,
                "price": price,
                "price_per_sqm": round(price / area, 2) if area > 0 else 0,
                "url": url,
                "description": ad.get("description", "").strip(),
                "title": ad.get("title", ""),
                "image_url": image_url,
                "city": city_name,
                "category_id": category_config.id,
                "category_name": category_config.name,
                "category_color": category_config.color,
            }
        )

    return filtered_ads, all_ads_data


def _fetch_for_region(
    region_name: str,
    region_config: RegionConfig,
    categories: list[CategoryConfig],
    runtime_config: SearchRuntimeConfig,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    all_filtered_ads: list[dict[str, Any]] = []
    all_ads_data: list[dict[str, Any]] = []
    print(f"Run region={region_name} cities={region_config.cities}")

    for city in region_config.cities:
        for category in categories:
            filtered_ads, ads_data = _fetch_and_filter_ads_by_category(
                city, category, runtime_config
            )
            all_filtered_ads.extend(filtered_ads)
            all_ads_data.extend(ads_data)

    return all_filtered_ads, all_ads_data


def _safe_commit(session: Session) -> None:
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise


def run_monitoring_job() -> int:
    settings = get_settings()
    db.init_db()
    runtime_config = load_search_settings()
    _clean_reports_directory()

    started_at = datetime.now()
    session = next(db.get_db())
    run = db.RunHistory(
        started_at=started_at.isoformat(),
        status="started",
        total_ads=0,
        total_filtered_ads=0,
        total_new_listings=0,
        reports_generated=0,
        emails_sent=0,
    )
    session.add(run)
    _safe_commit(session)
    session.refresh(run)
    run_id = run.id

    region_stats: list[dict[str, Any]] = []
    try:
        recipients = runtime_config.recipient_emails or [settings.recipient_email]
        recipients = [item for item in recipients if item]

        for region_name, region_config in settings.regions_config.items():
            stats = RegionRunStats(region_name=region_name)
            all_filtered_ads, all_ads_data = _fetch_for_region(
                region_name=region_name,
                region_config=region_config,
                categories=runtime_config.categories,
                runtime_config=runtime_config,
            )
            stats.ads_total = len(all_ads_data)
            stats.ads_filtered = len(all_filtered_ads)
            run.total_ads += stats.ads_total
            run.total_filtered_ads += stats.ads_filtered

            if not all_filtered_ads:
                for recipient in recipients:
                    sent = send_no_new_listings_email(
                        subject=(
                            f"Отчет по недвижимости за {datetime.now().strftime('%d.%m.%Y')} "
                            f"({region_name}): новых объявлений нет"
                        ),
                        recipient_email=recipient,
                    )
                    run.emails_sent += 1 if sent else 0
                    stats.email_sent = stats.email_sent or sent
                region_stats.append(stats.__dict__)
                continue

            new_listings_added: list[dict[str, Any]] = []
            for ad in all_filtered_ads:
                try:
                    if db.is_listing_new(session, address=ad["address"], area=ad["area"]):
                        db.add_listing(session, ad)
                        new_listings_added.append(ad)
                except Exception as exc:
                    session.rollback()
                    print(f"DB add failed for url={ad.get('url')}: {exc}")

            stats.new_listings = len(new_listings_added)
            run.total_new_listings += stats.new_listings

            if new_listings_added:
                excel_path = create_excel_report(new_listings_added, city=region_name)
                map_path = create_map_report(new_listings_added, all_ads_data, city=region_name)
                stats.reports_generated = bool(excel_path and map_path)
                run.reports_generated += 1 if stats.reports_generated else 0
                if stats.reports_generated:
                    for recipient in recipients:
                        sent = send_email_with_reports(
                            subject=(
                                f"Новые объекты недвижимости - {region_name} - "
                                f"{datetime.now().strftime('%d.%m.%Y')}"
                            ),
                            recipient_email=recipient,
                            excel_path=excel_path,
                            map_path=map_path,
                            city=region_name,
                        )
                        run.emails_sent += 1 if sent else 0
                        stats.email_sent = stats.email_sent or sent
            else:
                for recipient in recipients:
                    sent = send_no_new_listings_email(
                        subject=(
                            f"Отчет по недвижимости за {datetime.now().strftime('%d.%m.%Y')} "
                            f"({region_name}): новых объявлений нет"
                        ),
                        recipient_email=recipient,
                    )
                    run.emails_sent += 1 if sent else 0
                    stats.email_sent = stats.email_sent or sent

            region_stats.append(stats.__dict__)

        run.status = "success"
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        raise
    finally:
        run.finished_at = datetime.now().isoformat()
        run.details_json = json.dumps(region_stats, ensure_ascii=False)
        _safe_commit(session)
        session.close()

    return run_id
