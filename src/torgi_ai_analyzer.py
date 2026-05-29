"""
AI-анализ лотов torgi.gov.ru.

Два отдельных промпта по ТЗ:
  - SALE: анализ лотов продажи (ремонт + аренда / ремонт + продажа / собственное использование)
  - RENT: анализ лотов аренды (субаренда / выкуп через 2 года по ФЗ-159)
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from search_settings_store import load_search_settings
from settings import get_settings

REPORTS_DIR = Path(__file__).parent.parent / "reports"

_SYSTEM = (
    "Ты — эксперт по инвестициям в коммерческую недвижимость СПб и Москвы с 20-летним опытом. "
    "Отвечай строго валидным JSON без markdown и без лишнего текста вне JSON. "
    "Все текстовые поля JSON заполняй только на русском языке."
)

# ──────────────────────────────────────────────────────────────────────────────
# Промпт для ПРОДАЖИ
# ──────────────────────────────────────────────────────────────────────────────
_SALE_PROMPT_TEMPLATE = """\
Ты анализируешь результаты городских торгов по приватизации нежилых помещений
(продажа государственного имущества через аукцион АО «РАД» и аналогичных организаторов).
ВАЖНО: все текстовые поля в ответе должны быть только на русском языке.

СПЕЦИФИКА:
- Объект продаётся городом «как есть» — почти всегда требует ремонта.
- Состояние: как правило, убитое / советский ремонт / после отказавшихся арендаторов.

ОРИЕНТИРЫ РЫНКА ПРОДАЖ (СПб, данные 2025–2026):
Медиана цены на городских торгах: ~99 т.р./м²
Рыночная цена аналогов с ремонтом:
  центр / Петроградка / Васильевский: 250–450 т.р./м²
  спальные районы (1 этаж, витрины): 150–280 т.р./м²
  цоколь / 2+ этаж без лифта: 80–150 т.р./м²
Средний рост цены на торгах: +38% к стартовой.

СТРАТЕГИИ:
1. РЕМОНТ + СДАТЬ В АРЕНДУ
   — Полный ремонт (эконом 20–35 т.р./м², стандарт 40–65 т.р./м²)
   — cap rate = годовая аренда / (цена покупки + ремонт) × 100%
2. РЕМОНТ + ПРОДАТЬ
   — прибыль = рыночная цена − цена торгов − ремонт
   — налог при продаже юрлица ~7% с прибыли + 5% НДС
3. СОБСТВЕННОЕ ИСПОЛЬЗОВАНИЕ
   — подходящие форматы, экономия на аренде

КРАСНЫЕ ФЛАГИ:
- Цоколь без окон и без отдельного входа с улицы
- 3+ этаж без лифта в жилом доме
- Площадь < 90 м²
- Объект выставлялся > 3 раз подряд без продажи
- Пром. зона / вдали от трафика

Отвечай строго в JSON:
{{
  "report_type": "city_auction_sales",
  "date": "{date}",
  "city": "{city}",
  "total_lots": {total},
  "lots_sold": 0,
  "lots_failed": 0,
  "avg_price_growth_pct": 0.0,
  "top_picks": [
    {{
      "rank": 1,
      "address": "...",
      "lot_code": "...",
      "area_m2": 0,
      "auction_start_price": 0,
      "auction_final_price": 0,
      "price_per_m2": 0,
      "price_growth_pct": 0.0,
      "floor": "...",
      "entrances": "...",
      "listing_url": "...",
      "condition_assumption": "убитое / советский ремонт / после арендаторов / неизвестно",
      "strategies": {{
        "renovate_and_rent": {{
          "renovation_cost_per_m2": 0,
          "renovation_total": 0,
          "total_investment": 0,
          "market_rent_per_m2": 0,
          "monthly_income": 0,
          "cap_rate_pct": 0.0,
          "payback_years": 0.0,
          "verdict": "..."
        }},
        "renovate_and_sell": {{
          "renovation_cost_total": 0,
          "market_price_after_per_m2": 0,
          "market_price_after_total": 0,
          "gross_profit": 0,
          "margin_pct": 0.0,
          "verdict": "..."
        }},
        "own_use": {{
          "suitable_formats": ["..."],
          "rent_saving_per_month": 0,
          "verdict": "..."
        }}
      }},
      "pros": ["..."],
      "red_flags": ["..."],
      "overall_score": 7,
      "summary": "..."
    }}
  ],
  "rejected": [
    {{
      "address": "...",
      "lot_code": "...",
      "reason": "...",
      "reject_category": "переоценён | не профиль | красный флаг | низкий cap rate | данных мало"
    }}
  ],
  "analyst_note": "..."
}}

Дата: {date}
Регион: {city}
Лоты:
{payload}
"""

# ──────────────────────────────────────────────────────────────────────────────
# Промпт для АРЕНДЫ
# ──────────────────────────────────────────────────────────────────────────────
_RENT_PROMPT_TEMPLATE = """\
Ты анализируешь результаты городских торгов на право аренды нежилых помещений,
принадлежащих городу или федеральным структурам.
ВАЖНО: все текстовые поля в ответе должны быть только на русском языке.

СПЕЦИФИКА:
- Арендуется государственное имущество через аукцион на повышение ставки.
- Право выкупа (ФЗ-159): аренда 2+ лет → преимущественное право выкупа по рыночной стоимости.
  Стратегия: арендуешь → платишь ниже рынка → через 2 года выкупаешь по рыночной оценке.

ОРИЕНТИРЫ ГОРОДСКИХ СТАВОК АРЕНДЫ (СПб, 2025–2026):
Медианная итоговая ставка на торгах: ~770 руб/м²/мес
Максимум (топ-локации): до 19 500 руб/м²/мес
ВАЖНО: городская ставка, как правило, НИЖЕ рыночной — встроенный дисконт. НО ставки на торгах по
многим объектам улетают в космос и экономика может не сходиться.

СТРАТЕГИИ:
1. АРЕНДОВАТЬ + СУБАРЕНДОВАТЬ (если разрешено договором)
   — субаренда по рынку − городская ставка = прибыль
2. АРЕНДОВАТЬ + ВЫКУПИТЬ ЧЕРЕЗ 2 ГОДА (ФЗ-159)
   — суммарные платежи за 2 года + цена выкупа vs прямая покупка аналога сейчас
   — только если дисконт к рынку > 30%

КРАСНЫЕ ФЛАГИ:
- Цоколь без окон и без отдельного входа с улицы
- 3+ этаж без лифта
- Площадь < 90 м²
- Пром. зона / вдали от трафика

Отвечай строго в JSON:
{{
  "report_type": "city_auction_rent",
  "date": "{date}",
  "city": "{city}",
  "total_lots": {total},
  "lots_concluded": 0,
  "lots_failed": 0,
  "median_rate_per_m2": 0,
  "median_growth_pct": 0.0,
  "top_picks": [
    {{
      "rank": 1,
      "address": "...",
      "lot_code": "...",
      "area_m2": 0,
      "floor": "...",
      "entrances": "...",
      "city_rate_start_per_m2": 0,
      "city_rate_final_per_m2": 0,
      "city_rate_annual": 0,
      "rate_growth_pct": 0.0,
      "market_rate_per_m2": 0,
      "discount_to_market_pct": 0.0,
      "monthly_saving_vs_market": 0,
      "auction_status": "...",
      "listing_url": "...",
      "strategies": {{
        "own_business": {{
          "suitable_formats": ["..."],
          "annual_saving_vs_market": 0,
          "verdict": "..."
        }},
        "sublease": {{
          "applicable": true,
          "sublease_rate_per_m2": 0,
          "monthly_profit": 0,
          "annual_profit": 0,
          "risk_note": "...",
          "verdict": "..."
        }},
        "rent_then_buyout": {{
          "applicable": true,
          "estimated_buyout_price": 0,
          "total_rent_2y": 0,
          "total_cost_with_buyout": 0,
          "market_analog_price_now": 0,
          "saving_vs_direct_buy": 0,
          "cap_rate_after_buyout_pct": 0.0,
          "verdict": "..."
        }}
      }},
      "competition_analysis": "...",
      "pros": ["..."],
      "red_flags": ["..."],
      "overall_score": 7,
      "summary": "..."
    }}
  ],
  "rejected": [
    {{
      "address": "...",
      "lot_code": "...",
      "city_rate_per_m2": 0,
      "market_rate_per_m2": 0,
      "reason": "...",
      "reject_category": "переоценён | не профиль | красный флаг | ставка выше рынка | данных мало"
    }}
  ],
  "analyst_note": "..."
}}

Дата: {date}
Регион: {city}
Лоты:
{payload}
"""


@dataclass
class TorgiAIResult:
    report_type: str
    summary: str
    report_path: str | None
    raw_response: dict[str, Any] | None = None
    error: str | None = None


def _call_ollama(prompt: str, system_prompt: str) -> dict[str, Any]:
    settings = get_settings()
    headers = {"Content-Type": "application/json"}
    if settings.ollama_api_key:
        headers["Authorization"] = f"Bearer {settings.ollama_api_key}"

    body = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2},
        "keep_alive": settings.ollama_keep_alive,
    }

    last_error: str | None = None
    for attempt in range(1, settings.ollama_max_retries + 1):
        try:
            resp = requests.post(
                settings.ollama_chat_url,
                json=body,
                headers=headers,
                timeout=settings.ollama_timeout_seconds,
            )
            if resp.status_code in {429, 500, 502, 503, 504}:
                last_error = f"Ollama status={resp.status_code} attempt={attempt}"
                print(last_error)
                if attempt < settings.ollama_max_retries:
                    time.sleep(settings.ollama_retry_base_delay_seconds * (2 ** (attempt - 1)))
                    continue
                resp.raise_for_status()
            resp.raise_for_status()
            return resp.json()
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = f"Ollama connection error attempt={attempt}: {exc}"
            print(last_error)
            if attempt < settings.ollama_max_retries:
                time.sleep(settings.ollama_retry_base_delay_seconds * (2 ** (attempt - 1)))
                continue
        except requests.RequestException as exc:
            raise RuntimeError(f"Ollama request failed: {exc}") from exc

    raise RuntimeError(last_error or "Ollama failed after retries")


def _extract_text(data: dict[str, Any]) -> str:
    msg = data.get("message")
    if isinstance(msg, dict):
        return msg.get("content", "")
    return data.get("response", "")


def _safe_parse(text: str) -> dict[str, Any]:
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        s, e = text.find("{"), text.rfind("}")
        if s >= 0 and e > s:
            try:
                return json.loads(text[s: e + 1])
            except json.JSONDecodeError:
                pass
    return {}


def _format_sale_html(payload: dict[str, Any]) -> str:
    date = payload.get("date", "")
    city = payload.get("city", "")
    top_picks = payload.get("top_picks", []) or []
    rejected = payload.get("rejected", []) or []
    analyst_note = payload.get("analyst_note", "")

    picks_html = ""
    for p in top_picks:
        s = p.get("strategies", {}) or {}
        rar = s.get("renovate_and_rent") or {}
        ras = s.get("renovate_and_sell") or {}
        own = s.get("own_use") or {}
        flags = "".join(f"<li style='color:red'>⚠ {f}</li>" for f in (p.get("red_flags") or []))
        pros = "".join(f"<li style='color:green'>✓ {pr}</li>" for pr in (p.get("pros") or []))

        picks_html += f"""
        <div style='border:1px solid #ccc; border-radius:8px; padding:12px; margin-bottom:16px;'>
          <h4>#{p.get('rank','')} — {p.get('address','')}
            <small style='color:#555'>
              лот {p.get('lot_code','')} | {p.get('area_m2','')} м² |
              старт {p.get('auction_start_price','')} руб | {p.get('price_per_m2','')} руб/м²
            </small>
          </h4>
          <p><b>Состояние:</b> {p.get('condition_assumption','')}</p>
          <p><a href='{p.get("listing_url","#")}' target='_blank'>Ссылка на объявление</a></p>
          <ul>
            <li><b>Ремонт + Аренда</b>: cap rate {rar.get("cap_rate_pct","")}%,
                окупаемость {rar.get("payback_years","")} лет — {rar.get("verdict","")}</li>
            <li><b>Ремонт + Продажа</b>: прибыль {ras.get("gross_profit","")} руб,
                маржа {ras.get("margin_pct","")}% — {ras.get("verdict","")}</li>
            <li><b>Собственное использование</b>: {own.get("verdict","")}</li>
          </ul>
          <ul>{pros}</ul>
          <ul>{flags}</ul>
          <p><b>Оценка:</b> {p.get('overall_score','')}/10 — {p.get('summary','')}</p>
        </div>
        """

    rejected_html = "".join(
        f"<li><b>{r.get('address','')} [{r.get('lot_code','')}]</b>"
        f" [{r.get('reject_category','')}]: {r.get('reason','')}</li>"
        for r in rejected
    )

    return f"""<!DOCTYPE html>
<html lang='ru'>
<head><meta charset='utf-8'>
<title>AI — Торги Продажа {city} {date}</title>
<style>body{{font-family:Arial,sans-serif;line-height:1.5;padding:20px;max-width:900px}}
h2{{color:#2c3e50}}h3{{border-bottom:1px solid #eee;padding-bottom:6px}}</style>
</head><body>
<h2>AI-отчёт городских торгов (Продажа) — {city}</h2>
<p><b>Дата:</b> {date} | <b>Лотов:</b> {payload.get("total_lots",0)}</p>
<h3>Топ лотов ({len(top_picks)})</h3>
{picks_html or "<p>Нет лотов, прошедших отбор.</p>"}
<h3>Отклонённые ({len(rejected)})</h3>
<ul>{rejected_html or "<li>—</li>"}</ul>
<h3>Вывод аналитика</h3>
<p>{analyst_note}</p>
</body></html>"""


def _format_rent_html(payload: dict[str, Any]) -> str:
    date = payload.get("date", "")
    city = payload.get("city", "")
    top_picks = payload.get("top_picks", []) or []
    rejected = payload.get("rejected", []) or []
    analyst_note = payload.get("analyst_note", "")

    picks_html = ""
    for p in top_picks:
        s = p.get("strategies", {}) or {}
        own = s.get("own_business") or {}
        sub = s.get("sublease") or {}
        buyout = s.get("rent_then_buyout") or {}
        flags = "".join(f"<li style='color:red'>⚠ {f}</li>" for f in (p.get("red_flags") or []))
        pros = "".join(f"<li style='color:green'>✓ {pr}</li>" for pr in (p.get("pros") or []))

        picks_html += f"""
        <div style='border:1px solid #ccc; border-radius:8px; padding:12px; margin-bottom:16px;'>
          <h4>#{p.get('rank','')} — {p.get('address','')}
            <small style='color:#555'>
              лот {p.get('lot_code','')} | {p.get('area_m2','')} м² |
              старт {p.get('city_rate_start_per_m2','')} руб/м²/мес →
              итог {p.get('city_rate_final_per_m2','')} руб/м²/мес |
              рынок {p.get('market_rate_per_m2','')} руб/м²/мес |
              дисконт {p.get('discount_to_market_pct','')}%
            </small>
          </h4>
          <p><a href='{p.get("listing_url","#")}' target='_blank'>Ссылка на объявление</a></p>
          <ul>
            <li><b>Под бизнес</b>: {own.get("verdict","")}</li>
            <li><b>Субаренда</b>: прибыль/мес {sub.get("monthly_profit","")} руб —
                {sub.get("verdict","")}</li>
            <li><b>Выкуп через 2 года (ФЗ-159)</b>:
                экономия {buyout.get("saving_vs_direct_buy","")} руб —
                cap rate после {buyout.get("cap_rate_after_buyout_pct","")}% —
                {buyout.get("verdict","")}</li>
          </ul>
          <p><b>Конкуренция:</b> {p.get('competition_analysis','')}</p>
          <ul>{pros}</ul>
          <ul>{flags}</ul>
          <p><b>Оценка:</b> {p.get('overall_score','')}/10 — {p.get('summary','')}</p>
        </div>
        """

    rejected_html = "".join(
        f"<li><b>{r.get('address','')} [{r.get('lot_code','')}]</b>"
        f" [{r.get('reject_category','')}]: {r.get('reason','')}</li>"
        for r in rejected
    )

    return f"""<!DOCTYPE html>
<html lang='ru'>
<head><meta charset='utf-8'>
<title>AI — Торги Аренда {city} {date}</title>
<style>body{{font-family:Arial,sans-serif;line-height:1.5;padding:20px;max-width:900px}}
h2{{color:#2c3e50}}h3{{border-bottom:1px solid #eee;padding-bottom:6px}}</style>
</head><body>
<h2>AI-отчёт городских торгов (Аренда) — {city}</h2>
<p><b>Дата:</b> {date} | <b>Лотов:</b> {payload.get("total_lots",0)}</p>
<h3>Топ лотов ({len(top_picks)})</h3>
{picks_html or "<p>Нет лотов, прошедших отбор.</p>"}
<h3>Отклонённые ({len(rejected)})</h3>
<ul>{rejected_html or "<li>—</li>"}</ul>
<h3>Вывод аналитика</h3>
<p>{analyst_note}</p>
</body></html>"""


def _compact_lot(lot: dict[str, Any]) -> dict[str, Any]:
    return {
        "lot_code": lot.get("lot_code", ""),
        "address": lot.get("address", ""),
        "city": lot.get("city", ""),
        "area_m2": lot.get("area"),
        "start_price": lot.get("start_price"),
        "price_per_sqm": lot.get("price_per_sqm"),
        "deposit": lot.get("deposit"),
        "bidding_end_time": lot.get("bidding_end_time"),
        "description": (lot.get("description") or "")[:1500],
        "url": lot.get("url", ""),
    }


def analyze_torgi_lots(
    lots: list[dict[str, Any]],
    transaction_type: str,
    city: str = "Санкт-Петербург и Москва",
) -> TorgiAIResult:
    """
    transaction_type: 'sale' | 'rent'
    """
    settings = get_settings()
    if not settings.ollama_enabled or not lots:
        return TorgiAIResult(
            report_type=transaction_type,
            summary="AI-анализ выключен или нет лотов.",
            report_path=None,
        )

    try:
        runtime_config = load_search_settings()
    except Exception:
        runtime_config = None

    system_prompt = (
        (runtime_config.torgi_ai_system_prompt or "").strip()
        if runtime_config
        else ""
    ) or _SYSTEM
    sale_prompt_template = (
        (runtime_config.torgi_ai_sale_prompt_template or "").strip()
        if runtime_config
        else ""
    ) or _SALE_PROMPT_TEMPLATE
    rent_prompt_template = (
        (runtime_config.torgi_ai_rent_prompt_template or "").strip()
        if runtime_config
        else ""
    ) or _RENT_PROMPT_TEMPLATE

    date = time.strftime("%Y-%m-%d")
    compact = [_compact_lot(lot) for lot in lots]
    payload_str = json.dumps(compact, ensure_ascii=False)

    if transaction_type == "sale":
        prompt = sale_prompt_template.format(
            date=date, city=city, total=len(compact), payload=payload_str
        )
    else:
        prompt = rent_prompt_template.format(
            date=date, city=city, total=len(compact), payload=payload_str
        )

    try:
        raw = _call_ollama(prompt, system_prompt)
        text = _extract_text(raw)
        model_payload = _safe_parse(text)

        analyst_note = model_payload.get("analyst_note", "")
        top_count = len(model_payload.get("top_picks", []) or [])
        summary = analyst_note or f"AI выбрал {top_count} лот(ов) из {len(lots)}."

        REPORTS_DIR.mkdir(exist_ok=True)
        ts = time.strftime("%Y-%m-%d_%H%M%S")
        filename = f"torgi_ai_{transaction_type}_{ts}.html"
        report_path = REPORTS_DIR / filename

        html = _format_sale_html(model_payload) if transaction_type == "sale" else _format_rent_html(model_payload)
        report_path.write_text(html, encoding="utf-8")

        return TorgiAIResult(
            report_type=transaction_type,
            summary=summary,
            report_path=str(report_path),
            raw_response=model_payload,
        )
    except Exception as exc:
        return TorgiAIResult(
            report_type=transaction_type,
            summary=f"AI-анализ не выполнен: {exc}",
            report_path=None,
            error=str(exc),
        )
