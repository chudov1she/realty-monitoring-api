from __future__ import annotations

import json
import re
import time
from html import escape
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import requests
from sqlalchemy.orm import Session

import database as db
from ai_analyzer import analyze_listings_with_ai
from email_sender import send_email_with_reports, send_no_new_listings_email
from excel_generator import _clean_reports_directory, create_excel_report
from map_generator import create_map_report
from services.torgi_run_service import run_torgi_job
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


@dataclass
class MonitoringRunStats:
    total_ads: int = 0
    total_filtered: int = 0
    total_new: int = 0
    regions: list[dict[str, Any]] = field(default_factory=list)
    reports_generated: bool = False
    emails_sent: int = 0
    ai_summary: str = ""
    ai_report_path: str | None = None
    ai_error: str | None = None


def _fmt_num(value: Any, suffix: str = "") -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "—"
    if num.is_integer():
        base = f"{int(num):,}".replace(",", " ")
    else:
        base = f"{num:,.2f}".replace(",", " ").rstrip("0").rstrip(".")
    return f"{base} {suffix}".strip()


def _render_pills(items: list[str], bg: str, color: str, border: str) -> str:
    normalized: list[str] = []
    for raw in (items or []):
        # Иногда модель присылает несколько пунктов одной строкой без разделителей:
        # "Первая линияВысокий трафик...Хорошие тех. характеристики..."
        text = str(raw or "").strip()
        if not text:
            continue
        text = re.sub(r"(?<=[а-яё\)])(?=[А-ЯЁ])", " | ", text)
        text = text.replace("•", "|").replace(";", "|")
        parts = [p.strip(" -\t\r\n") for p in re.split(r"\s*\|\s*", text) if p.strip()]
        normalized.extend(parts if parts else [text])

    if not normalized:
        return ""

    return "".join(
        f"<span style=\"display:inline-block;margin:4px 6px 0 0;padding:4px 10px;border-radius:999px;"
        f"background:{bg};color:{color};border:1px solid {border};font-size:12px;line-height:1.2;\">"
        f"{escape(str(item))}</span>"
        for item in normalized
    )


def _render_ads_cards_html(ai_picks: list[dict[str, Any]]) -> str:
    cards: list[str] = []
    for pick in ai_picks:
        total_price_mln = pick.get("total_price_mln")
        total_price = (
            f"{float(total_price_mln):.2f} млн руб." if total_price_mln not in (None, "") else "—"
        )
        score = int(pick.get("overall_score") or 0)
        strategies = pick.get("strategies") or {}
        as_is = strategies.get("rent_as_is") or {}
        ren_rent = strategies.get("renovate_and_rent") or {}
        ren_sell = strategies.get("renovate_and_sell") or {}
        pros = _render_pills(
            [str(v) for v in (pick.get("pros") or [])][:6],
            "#ecfdf3",
            "#166534",
            "#bbf7d0",
        )
        flags = _render_pills(
            [str(v) for v in (pick.get("red_flags") or [])][:6],
            "#fef2f2",
            "#991b1b",
            "#fecaca",
        )
        strategy_row = (
            f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin-top:10px;\">"
            f"<tr>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
            f"<b>Сдать as is</b><br>{escape(str(as_is.get('verdict') or '—'))}<br>"
            f"<span style=\"color:#065f46;\">cap rate {_fmt_num(as_is.get('cap_rate_pct'), '%')}</span></td>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
            f"<b>Ремонт + аренда</b><br>{escape(str(ren_rent.get('verdict') or '—'))}<br>"
            f"<span style=\"color:#92400e;\">cap rate {_fmt_num(ren_rent.get('cap_rate_after_pct'), '%')}</span></td>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
            f"<b>Ремонт + продажа</b><br>{escape(str(ren_sell.get('verdict') or '—'))}<br>"
            f"<span style=\"color:#1e3a8a;\">потенциал {_fmt_num(ren_sell.get('potential_gain_mln'), 'млн')}</span></td>"
            f"</tr></table>"
        )
        cards.append(
            f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" "
            f"style=\"border:1px solid #d1d5db;border-radius:10px;background:#ffffff;margin-top:10px;\">"
            f"<tr><td style=\"padding:12px;\">"
            f"<div style=\"font-size:16px;font-weight:700;line-height:1.3;color:#111827;\">"
            f"{escape(str(pick.get('address') or 'Объявление'))}</div>"
            f"<div style=\"font-size:13px;line-height:1.45;color:#4b5563;margin-top:4px;\">"
            f"{escape(str(pick.get('property_type') or 'коммерческая недвижимость'))} · "
            f"score {score}/10</div>"
            f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin-top:10px;\">"
            f"<tr>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#6b7280;\">Площадь<br><b style=\"font-size:14px;color:#111827;\">{_fmt_num(pick.get('area_m2'), 'м²')}</b></td>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#6b7280;\">Итого<br><b style=\"font-size:14px;color:#111827;\">{total_price}</b></td>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#6b7280;\">Цена/м²<br><b style=\"font-size:14px;color:#111827;\">{_fmt_num(pick.get('price_per_m2'), 'руб.')}</b></td>"
            f"</tr>"
            f"</table>"
            f"{strategy_row}"
            f"<div style=\"margin-top:8px;\">{pros}</div>"
            f"<div style=\"margin-top:4px;\">{flags}</div>"
            f"<div style=\"font-size:12px;line-height:1.55;color:#374151;margin-top:8px;\">"
            f"{escape(str(pick.get('summary') or ''))[:320]}</div>"
            f"<div style=\"font-size:12px;line-height:1.55;color:#374151;margin-top:6px;\"><b>Торг:</b> "
            f"{escape(str(pick.get('negotiation_tip') or '—'))}</div>"
            f"<div style=\"font-size:12px;line-height:1.55;color:#6b7280;margin-top:6px;\"><b>Из объявления:</b> "
            f"{escape(str(pick.get('original_description') or ''))[:400]}</div>"
            f"<div style=\"margin-top:10px;\"><a href=\"{escape(str(pick.get('listing_url') or '#'), quote=True)}\" "
            f"style=\"display:inline-block;background:#e0ecff;border:1px solid #b6d0ff;color:#1e40af;text-decoration:none;border-radius:8px;padding:7px 12px;font-size:12px;font-weight:700;\">Объявление</a></div>"
            f"</td></tr></table>"
        )

    if not cards:
        return ""
    return (
        "<div style=\"border:1px solid #dbeafe;background:#f8fbff;border-radius:10px;padding:12px 14px;margin:10px 0;\">"
        "<div style=\"font-size:15px;font-weight:700;color:#1e3a8a;margin-bottom:6px;\">"
        "Карточки объявлений (ads-api, AI top picks)</div>"
        f"<div style=\"font-size:13px;line-height:1.55;color:#1f2937;\"><b>Объектов:</b> {len(cards)}</div>"
        f"{''.join(cards)}"
        "</div>"
    )


def _render_torgi_cards_html(torgi_artifacts: dict[str, Any]) -> str:
    sale_summary = torgi_artifacts.get("ai_sale_summary")
    rent_summary = torgi_artifacts.get("ai_rent_summary")

    ai_summary_parts: list[str] = []
    if sale_summary:
        ai_summary_parts.append(
            f"<div style=\"font-size:13px;line-height:1.55;color:#1f2937;margin-top:8px;\">"
            f"<b>Продажа:</b> {escape(str(sale_summary))}</div>"
        )
    if rent_summary:
        ai_summary_parts.append(
            f"<div style=\"font-size:13px;line-height:1.55;color:#1f2937;margin-top:6px;\">"
            f"<b>Аренда:</b> {escape(str(rent_summary))}</div>"
        )
    ai_summary = "".join(ai_summary_parts)

    preview_cards: list[str] = []
    for lot in (torgi_artifacts.get("ai_top_picks_for_email") or []):
        tx = "Аренда" if lot.get("transaction_type") == "rent" else "Продажа"
        tx_bg = "#dbeafe" if tx == "Аренда" else "#dcfce7"
        tx_color = "#1e40af" if tx == "Аренда" else "#166534"
        score = int(lot.get("ai_score") or 0)
        strategies = lot.get("strategies") or {}
        pros = _render_pills(
            [str(v) for v in (lot.get("pros") or [])][:6],
            "#ecfdf3",
            "#166534",
            "#bbf7d0",
        )
        flags = _render_pills(
            [str(v) for v in (lot.get("red_flags") or [])][:6],
            "#fef2f2",
            "#991b1b",
            "#fecaca",
        )
        if tx == "Аренда":
            own = strategies.get("own_business") or {}
            sub = strategies.get("sublease") or {}
            buy = strategies.get("rent_then_buyout") or {}
            strategy_html = (
                f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin-top:10px;\">"
                f"<tr>"
                f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
                f"<b>Под бизнес</b><br>{escape(str(own.get('verdict') or '—'))}</td>"
                f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
                f"<b>Субаренда</b><br>{escape(str(sub.get('verdict') or '—'))}</td>"
                f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
                f"<b>Выкуп ФЗ-159</b><br>{escape(str(buy.get('verdict') or '—'))}</td>"
                f"</tr></table>"
            )
        else:
            rar = strategies.get("renovate_and_rent") or {}
            ras = strategies.get("renovate_and_sell") or {}
            own = strategies.get("own_use") or {}
            strategy_html = (
                f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin-top:10px;\">"
                f"<tr>"
                f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
                f"<b>Ремонт + аренда</b><br>{escape(str(rar.get('verdict') or '—'))}</td>"
                f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
                f"<b>Ремонт + продажа</b><br>{escape(str(ras.get('verdict') or '—'))}</td>"
                f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#374151;\">"
                f"<b>Собственное использование</b><br>{escape(str(own.get('verdict') or '—'))}</td>"
                f"</tr></table>"
            )
        preview_cards.append(
            f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" "
            f"style=\"border:1px solid #d1d5db;border-radius:10px;background:#ffffff;margin-top:10px;\">"
            f"<tr><td style=\"padding:12px;\">"
            f"<div style=\"font-size:16px;font-weight:700;line-height:1.3;color:#111827;\">{escape(str(lot.get('lot_name') or 'Лот'))}</div>"
            f"<div style=\"font-size:13px;line-height:1.45;color:#4b5563;margin-top:4px;\">{escape(str(lot.get('address') or 'Адрес не указан'))} · score {score}/10</div>"
            f"<div style=\"margin-top:8px;\">"
            f"<span style=\"display:inline-block;padding:4px 10px;border-radius:999px;background:{tx_bg};color:{tx_color};font-size:12px;font-weight:700;\">{tx}</span>"
            f"</div>"
            f"<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin-top:10px;\">"
            f"<tr>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#6b7280;\">Площадь<br><b style=\"font-size:14px;color:#111827;\">{_fmt_num(lot.get('area'), 'м²')}</b></td>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#6b7280;\">Цена<br><b style=\"font-size:14px;color:#111827;\">{_fmt_num(lot.get('start_price'), 'руб.')}</b></td>"
            f"<td width=\"33%\" style=\"padding:6px 8px;border:1px solid #e5e7eb;font-size:12px;color:#6b7280;\">Цена/м²<br><b style=\"font-size:14px;color:#111827;\">{_fmt_num(lot.get('price_per_sqm'), 'руб.')}</b></td>"
            f"</tr>"
            f"</table>"
            f"{strategy_html}"
            f"<div style=\"margin-top:8px;\">{pros}</div>"
            f"<div style=\"margin-top:4px;\">{flags}</div>"
            f"<div style=\"font-size:12px;line-height:1.5;color:#4b5563;margin-top:8px;\">Окончание подачи: <b>{escape(str(lot.get('bidding_end_time') or '—'))}</b></div>"
            f"<div style=\"font-size:12px;line-height:1.55;color:#374151;margin-top:8px;\">{escape(str(lot.get('ai_summary') or ''))[:320]}</div>"
            f"<div style=\"margin-top:10px;\"><a href=\"{escape(str(lot.get('url') or '#'), quote=True)}\" "
            f"style=\"display:inline-block;background:#e0ecff;border:1px solid #b6d0ff;color:#1e40af;text-decoration:none;border-radius:8px;padding:7px 12px;font-size:12px;font-weight:700;\">Объявление</a></div>"
            f"</td></tr></table>"
        )
    cards_html = "".join(preview_cards)

    if not ai_summary and not cards_html and not torgi_artifacts.get("new_lots") and not torgi_artifacts.get("total_lots"):
        return ""

    total_lots = int(torgi_artifacts.get("total_lots") or 0)
    new_lots = int(torgi_artifacts.get("new_lots") or 0)

    return (
        f"<div style=\"border:1px solid #dcfce7;background:#f7fff8;border-radius:10px;padding:12px 14px;margin:10px 0;\">"
        f"<div style=\"font-size:15px;font-weight:700;color:#166534;margin-bottom:6px;\">"
        f"Карточки объявлений (torgi.gov.ru, AI top picks)</div>"
        f"<div style=\"font-size:13px;line-height:1.55;color:#1f2937;\">"
        f"<b>Статистика:</b> новых лотов: {new_lots}, всего лотов: {total_lots}, прошли AI: {len(preview_cards)}.</div>"
        f"{ai_summary}"
        f"{cards_html}"
        f"</div>"
    )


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

        # Ценовые фильтры из runtime config
        if runtime_config.price_min is not None and price < runtime_config.price_min:
            continue
        if runtime_config.price_max is not None and price > runtime_config.price_max:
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

    stats = MonitoringRunStats()

    try:
        recipients = runtime_config.recipient_emails or [settings.recipient_email]
        recipients = [r for r in recipients if r]

        # ── Собираем данные по ВСЕМ регионам ──────────────────────────────
        all_new_listings: list[dict[str, Any]] = []
        all_ads_data_combined: list[dict[str, Any]] = []

        for region_name, region_config in settings.regions_config.items():
            region_stat = RegionRunStats(region_name=region_name)
            filtered_ads, ads_data = _fetch_for_region(
                region_name=region_name,
                region_config=region_config,
                categories=runtime_config.categories,
                runtime_config=runtime_config,
            )
            region_stat.ads_total = len(ads_data)
            region_stat.ads_filtered = len(filtered_ads)
            stats.total_ads += region_stat.ads_total
            stats.total_filtered += region_stat.ads_filtered

            all_ads_data_combined.extend(ads_data)

            new_in_region: list[dict[str, Any]] = []
            for ad in filtered_ads:
                try:
                    if db.is_listing_new(session, address=ad["address"], area=ad["area"]):
                        db.add_listing(session, ad)
                        new_in_region.append(ad)
                except Exception as exc:
                    session.rollback()
                    print(f"DB add failed for url={ad.get('url')}: {exc}")

            region_stat.new_listings = len(new_in_region)
            stats.total_new += region_stat.new_listings
            all_new_listings.extend(new_in_region)
            stats.regions.append(region_stat.__dict__)

        run.total_ads = stats.total_ads
        run.total_filtered_ads = stats.total_filtered
        run.total_new_listings = stats.total_new

        # ── Если нет новых объектов — отправляем одно уведомление ─────────
        if not all_new_listings:
            subject = (
                f"Отчет по недвижимости за {datetime.now().strftime('%d.%m.%Y')}: "
                "новых объявлений нет"
            )
            for recipient in recipients:
                sent = send_no_new_listings_email(subject=subject, recipient_email=recipient)
                run.emails_sent += 1 if sent else 0
                stats.emails_sent += 1 if sent else 0
        else:
            # ── Генерируем 1 объединённый Excel ───────────────────────────
            excel_path = create_excel_report(all_new_listings, city="Москва и Санкт-Петербург")

            # ── AI-анализ запускаем ДО карты (если не выключен через runtime config) ─
            settings = get_settings()
            run_ai = (
                runtime_config.ai_enabled
                if runtime_config.ai_enabled is not None
                else settings.ollama_enabled
            )
            ai_result = (
                analyze_listings_with_ai(
                    region_name="Москва и Санкт-Петербург", listings=all_new_listings
                )
                if run_ai
                else None
            )

            if ai_result:
                stats.ai_summary = ai_result.summary
                stats.ai_report_path = ai_result.report_path
                stats.ai_error = ai_result.error

            # Извлекаем top_picks и rejected из сырого JSON-ответа AI
            ai_raw = (ai_result.raw_response or {}) if ai_result else {}
            ai_top_picks_all: list[dict] = ai_raw.get("top_picks") or []
            ai_rejected: list[dict] = ai_raw.get("rejected") or []

            # Фильтр по минимальному AI score (0 = не фильтровать)
            min_score = runtime_config.ai_min_score
            ai_top_picks_filtered = ai_top_picks_all
            if min_score > 0 and ai_top_picks_all:
                ai_top_picks_filtered = [
                    p for p in ai_top_picks_all
                    if (p.get("overall_score") or 0) >= min_score
                ]
                print(
                    f"AI score filter (>={min_score}): "
                    f"{len(ai_top_picks_filtered)} объектов прошли"
                )

            # ── Генерируем 1 объединённую карту с AI-данными в попапах ───
            # На карту передаём ВСЕ top_picks, чтобы не было пропусков score на метках.
            map_path = create_map_report(
                all_new_listings,
                all_ads_data_combined,
                city="Санкт-Петербург",
                ai_top_picks=ai_top_picks_all,
                ai_rejected=ai_rejected,
            )

            reports_ok = bool(excel_path and map_path)
            run.reports_generated += 1 if reports_ok else 0
            stats.reports_generated = reports_ok

            if reports_ok:
                # Торги прогоняем в тандеме и не шлем отдельное письмо.
                torgi_html_block = ""
                ads_html_block = _render_ads_cards_html(ai_top_picks_filtered)
                torgi_attachments: list[str] = []
                try:
                    _, torgi_artifacts = run_torgi_job(send_email=False, return_artifacts=True)
                    if torgi_artifacts:
                        torgi_html_block = _render_torgi_cards_html(torgi_artifacts)
                        for p in (
                            torgi_artifacts.get("excel_path"),
                        ):
                            if p:
                                torgi_attachments.append(p)
                except Exception as exc:
                    raise RuntimeError(f"Torgi tandem step failed: {exc}") from exc

                subject = (
                    f"Новые объекты недвижимости — Москва и СПб — "
                    f"{datetime.now().strftime('%d.%m.%Y')} "
                    f"({stats.total_new} новых)"
                )
                for recipient in recipients:
                    sent = send_email_with_reports(
                        subject=subject,
                        recipient_email=recipient,
                        excel_path=excel_path,
                        map_path=map_path,
                        city="Москва и Санкт-Петербург",
                        ai_summary=ai_result.summary if ai_result else "",
                        # AI отчеты больше не прикладываем HTML-файлами:
                        # только краткая AI-аналитика в тексте письма.
                        ai_report_path=None,
                        extra_html_blocks=[
                            block for block in (ads_html_block, torgi_html_block) if block
                        ] or None,
                        # Вложения: XLS ads + карта + XLS torgi.
                        extra_attachment_paths=torgi_attachments or None,
                    )
                    run.emails_sent += 1 if sent else 0
                    stats.emails_sent += 1 if sent else 0

        run.status = "success"
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        raise
    finally:
        run.finished_at = datetime.now().isoformat()
        run.details_json = json.dumps(
            {
                "regions": stats.regions,
                "ai_summary": stats.ai_summary,
                "ai_report_path": stats.ai_report_path,
                "ai_error": stats.ai_error,
            },
            ensure_ascii=False,
        )
        _safe_commit(session)
        session.close()

    return run_id
