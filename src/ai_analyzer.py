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

SYSTEM_PROMPT = (
    "Ты — эксперт по коммерческой недвижимости Москвы и Санкт-Петербурга с 20-летним опытом. "
    "Отвечай строго валидным JSON без markdown и без лишнего текста вне JSON. "
    "Все текстовые поля JSON заполняй только на русском языке."
)

USER_PROMPT_TEMPLATE = """\
Твоя задача: анализировать ежедневные листинги продажи коммерческих объектов и находить инвестиционно интересные.
ВАЖНО: отвечай только на русском языке (включая analyst_note, summary, reason, verdict и прочие строки).

Тебя интересуют ТОЛЬКО: офисные помещения, торговая недвижимость, ПСН (помещения свободного назначения), отдельно стоящие здания.
Игнорируй: земельные участки, склады без торговой функции, жилую недвижимость, переуступку права аренды (ППА).

Для каждого интересного объекта проведи анализ по трём стратегиям:
1. СДАТЬ AS IS — найди рыночную арендную ставку для данного типа и района; рассчитай месячный и годовой доход; рассчитай cap rate = годовой доход / цена покупки × 100%; вынеси вердикт.
2. РЕМОНТ + АРЕНДА — применяй только если помещение в черновой/предчистовой отделке или требует ремонта; оцени стоимость ремонта (эконом: 20–30 т.р./м², стандарт: 40–60 т.р./м²); рассчитай новую ставку и cap rate с учётом затрат на ремонт; вынеси вердикт.
3. РЕМОНТ + ПРОДАЖА — оцени рыночную цену аналогов после ремонта; рассчитай потенциальную прибыль: (цена продажи − цена покупки − ремонт); вынеси вердикт.

ОРИЕНТИРЫ ПО РЫНКУ СПб:
- Аренда офис (спальный район): 800–1 200 руб/м²/мес
- Аренда офис (бизнес-центр): 1 200–2 500 руб/м²/мес
- Аренда стрит-ретейл (спальник): 1 200–2 000 руб/м²/мес
- Аренда стрит-ретейл (центр): 2 500–7 000 руб/м²/мес
- Нормальный cap rate для СПб: 9–12%. Смотрим только cap rate > 10%.

ОРИЕНТИРЫ ПО РЫНКУ МОСКВЫ:
- Стрит-ретейл премиум (Тверская, Арбат, Кузнецкий мост): 4 200–10 000 руб/м²/мес
- ЦАО прочие улицы: 2 500–5 000 руб/м²/мес
- Зона Садовое–ТТК: 1 800–3 500 руб/м²/мес
- Спальные районы ТТК–МКАД: 1 200–2 500 руб/м²/мес
- ПСН/цоколь ЦАО с окнами: 1 500–2 500 руб/м²/мес
- Цоколь спальный район: 800–1 400 руб/м²/мес
- Нормальный cap rate для Москвы: 7–11%. Смотрим только cap rate > 10%.

КРАСНЫЕ ФЛАГИ (укажи явно):
- Цоколь / -1 этаж (заглубление >20 см — не ок для офиса), подвал
- Вход через общий подъезд, нет отдельного входа
- Земля в аренде у РЖД/госструктур или краткосрочной аренде
- Дубликат объявления (одинаковый адрес или артикул)
- Арендатор-сетевик с ставкой ниже рынка
- Обещания "откроют метро", "построят остановку" — не аргумент
- Нет реальной ссылки на объявление
- 3+ этаж без лифта
- Потолки < 2.7 м
- Торговая недвижимость: арендаторы Красное Белое, Апрель, Fix Price, Ярче, Светофор — не рассматриваем

Сравнивай объекты по адресу. Дубликаты: анализируй один лучший, остальные — в duplicates_found.

Отвечай строго в JSON (без markdown, только чистый JSON):
{
  "date": "YYYY-MM-DD",
  "city": "Москва и Санкт-Петербург",
  "total_listings": N,
  "commercial_count": N,
  "duplicates_found": [
    {"address": "...", "reason": "одинаковый артикул / адрес"}
  ],
  "market_note": "Краткое наблюдение по дню",
  "top_picks": [
    {
      "rank": 1,
      "address": "...",
      "area_m2": 0,
      "price_per_m2": 0,
      "total_price_mln": 0.0,
      "property_type": "стрит-ретейл | офис | ПСН",
      "condition": "черновая | предчистовая | чистовая | требует ремонта",
      "listing_url": "URL",
      "original_description": "Полный текст описания из объявления",
      "strategies": {
        "rent_as_is": {
          "applicable": true,
          "market_rent_per_m2": 0,
          "monthly_income": 0,
          "annual_income": 0,
          "cap_rate_pct": 0.0,
          "verdict": "..."
        },
        "renovate_and_rent": {
          "applicable": true,
          "renovation_cost_est": 0,
          "market_rent_after_per_m2": 0,
          "monthly_income_after": 0,
          "cap_rate_after_pct": 0.0,
          "verdict": "..."
        },
        "renovate_and_sell": {
          "applicable": true,
          "market_price_after_per_m2": 0,
          "renovation_cost_est": 0,
          "potential_gain_mln": 0.0,
          "verdict": "..."
        }
      },
      "pros": ["..."],
      "red_flags": ["..."],
      "stop_tenant_warning": null,
      "overall_score": 7,
      "negotiation_tip": "...",
      "summary": "2–3 предложения"
    }
  ],
  "rejected": [
    {
      "address": "...",
      "reason": "Подробная причина отказа с расчётом cap rate если применимо",
      "reject_category": "переоценён | не профиль | красный флаг | низкий cap rate | данных мало"
    }
  ],
  "analyst_note": "Итоговый вывод по дню в 2–3 предложения"
}

Регион: {region_name}
Количество объявлений: {count}
Дата анализа: {date}

Данные:
{payload}
"""


@dataclass
class AIAnalysisResult:
    summary: str
    report_path: str | None
    raw_response: dict[str, Any] | None = None
    error: str | None = None


def _build_prompt(region_name: str, listings: list[dict[str, Any]], prompt_template: str) -> str:
    compact_items: list[dict[str, Any]] = []
    for item in listings:
        compact_items.append(
            {
                "address": item.get("address", ""),
                "city": item.get("city", ""),
                "category": item.get("category_name", ""),
                "area_m2": item.get("area", 0),
                "price": item.get("price", 0),
                "price_per_sqm": item.get("price_per_sqm", 0),
                "title": item.get("title", ""),
                "description": (item.get("description", "") or "")[:2000],
                "url": item.get("url", ""),
            }
        )

    # Используем replace вместо .format() — шаблон содержит JSON-скобки { }
    return (
        prompt_template
        .replace("{region_name}", region_name)
        .replace("{count}", str(len(compact_items)))
        .replace("{date}", time.strftime("%Y-%m-%d"))
        .replace("{payload}", json.dumps(compact_items, ensure_ascii=False))
    )


def _extract_text_from_ollama_response(data: dict[str, Any]) -> str:
    message = data.get("message")
    if isinstance(message, dict) and isinstance(message.get("content"), str):
        return message["content"]
    if isinstance(data.get("response"), str):
        return data["response"]
    return ""


def _call_ollama_chat(prompt: str, system_prompt: str) -> dict[str, Any]:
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
            response = requests.post(
                settings.ollama_chat_url,
                json=body,
                headers=headers,
                timeout=settings.ollama_timeout_seconds,
            )

            if response.status_code in {429, 500, 502, 503, 504}:
                last_error = (
                    f"Ollama temporary status={response.status_code}, "
                    f"attempt={attempt}/{settings.ollama_max_retries}"
                )
                print(last_error)
                if attempt < settings.ollama_max_retries:
                    sleep_sec = settings.ollama_retry_base_delay_seconds * (2 ** (attempt - 1))
                    print(f"  Retry in {sleep_sec}s…")
                    time.sleep(sleep_sec)
                    continue
                response.raise_for_status()

            response.raise_for_status()
            return response.json()

        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = f"Ollama connection error (attempt {attempt}): {exc}"
            print(last_error)
            if attempt < settings.ollama_max_retries:
                sleep_sec = settings.ollama_retry_base_delay_seconds * (2 ** (attempt - 1))
                print(f"  Retry in {sleep_sec}s…")
                time.sleep(sleep_sec)
                continue
        except requests.RequestException as exc:
            raise RuntimeError(f"Ollama request failed: {exc}") from exc

    raise RuntimeError(last_error or "Ollama request failed after all retries")


def _safe_parse_model_json(text: str) -> dict[str, Any]:
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start: end + 1])
            except json.JSONDecodeError:
                pass
    return {}


def _format_html_report(region_name: str, payload: dict[str, Any]) -> str:
    date = payload.get("date", time.strftime("%Y-%m-%d"))
    total = payload.get("total_listings", 0)
    commercial = payload.get("commercial_count", 0)
    market_note = payload.get("market_note", "")
    analyst_note = payload.get("analyst_note", "")
    top_picks = payload.get("top_picks", []) or []
    rejected = payload.get("rejected", []) or []
    duplicates = payload.get("duplicates_found", []) or []

    def strategy_block(s: dict[str, Any], name: str) -> str:
        if not s.get("applicable"):
            return f"<li><b>{name}</b>: не применимо</li>"
        verdict = s.get("verdict", "")
        cap = s.get("cap_rate_pct") or s.get("cap_rate_after_pct")
        cap_str = f", cap rate: <b>{cap}%</b>" if cap else ""
        return f"<li><b>{name}</b>{cap_str}: {verdict}</li>"

    picks_html = ""
    for p in top_picks:
        strategies = p.get("strategies", {}) or {}
        flags = "".join(f"<li style='color:red'>⚠ {f}</li>" for f in (p.get("red_flags") or []))
        pros = "".join(f"<li style='color:green'>✓ {pr}</li>" for pr in (p.get("pros") or []))
        stop_warning = (
            f"<p style='color:red'><b>Stop-tenant:</b> {p['stop_tenant_warning']}</p>"
            if p.get("stop_tenant_warning")
            else ""
        )
        strat_html = "<ul>"
        strat_html += strategy_block(strategies.get("rent_as_is") or {}, "Сдать AS IS")
        strat_html += strategy_block(strategies.get("renovate_and_rent") or {}, "Ремонт + Аренда")
        strat_html += strategy_block(strategies.get("renovate_and_sell") or {}, "Ремонт + Продажа")
        strat_html += "</ul>"

        picks_html += f"""
        <div style='border:1px solid #ccc; border-radius:8px; padding:12px; margin-bottom:16px;'>
          <h4>#{p.get('rank','')} — {p.get('address','')}
            <span style='font-size:12px; color:#555;'>
              {p.get('property_type','')} | {p.get('area_m2','')} м² |
              {p.get('total_price_mln','')} млн руб | {p.get('price_per_m2','')} руб/м²
            </span>
          </h4>
          <p><b>Состояние:</b> {p.get('condition','')}</p>
          <p><a href='{p.get("listing_url","#")}' target='_blank'>Ссылка на объявление</a></p>
          <p><b>Описание:</b> {p.get('original_description','')[:600]}</p>
          <b>Стратегии:</b>{strat_html}
          <ul>{pros}</ul>
          <ul>{flags}</ul>
          {stop_warning}
          <p><b>Оценка:</b> {p.get('overall_score','')}/10</p>
          <p><b>Торг:</b> {p.get('negotiation_tip','')}</p>
          <p><i>{p.get('summary','')}</i></p>
        </div>
        """

    rejected_html = "".join(
        f"<li><b>{r.get('address','')}</b> [{r.get('reject_category','')}]: {r.get('reason','')}</li>"
        for r in rejected
    )
    duplicates_html = "".join(
        f"<li><b>{d.get('address','')}</b>: {d.get('reason','')}</li>"
        for d in duplicates
    )

    return f"""<!DOCTYPE html>
<html lang='ru'>
<head>
  <meta charset='utf-8'>
  <title>AI-отчёт {region_name} {date}</title>
  <style>
    body {{ font-family: Arial, sans-serif; line-height: 1.5; padding: 20px; max-width: 900px; }}
    h2 {{ color: #2c3e50; }}
    h3 {{ color: #34495e; border-bottom: 1px solid #eee; padding-bottom: 6px; }}
  </style>
</head>
<body>
  <h2>AI-отчёт по коммерческой недвижимости — {region_name}</h2>
  <p><b>Дата:</b> {date} | <b>Всего объявлений:</b> {total} | <b>Коммерческих:</b> {commercial}</p>
  <p><b>Наблюдение по дню:</b> {market_note}</p>

  <h3>Топ объектов ({len(top_picks)})</h3>
  {picks_html or "<p>Нет объектов, прошедших отбор.</p>"}

  <h3>Отклонённые ({len(rejected)})</h3>
  <ul>{rejected_html or "<li>—</li>"}</ul>

  <h3>Дубликаты ({len(duplicates)})</h3>
  <ul>{duplicates_html or "<li>—</li>"}</ul>

  <h3>Вывод аналитика</h3>
  <p>{analyst_note}</p>
</body>
</html>
"""


def analyze_listings_with_ai(region_name: str, listings: list[dict[str, Any]]) -> AIAnalysisResult:
    settings = get_settings()
    if not settings.ollama_enabled or not listings:
        return AIAnalysisResult(
            summary="AI-анализ выключен или нет данных.",
            report_path=None,
        )

    try:
        runtime_config = load_search_settings()
    except Exception:
        runtime_config = None

    system_prompt = (
        (runtime_config.ai_system_prompt or "").strip()
        if runtime_config
        else ""
    ) or SYSTEM_PROMPT
    user_prompt_template = (
        (runtime_config.ai_user_prompt_template or "").strip()
        if runtime_config
        else ""
    ) or USER_PROMPT_TEMPLATE

    prompt = _build_prompt(region_name, listings, user_prompt_template)

    try:
        raw = _call_ollama_chat(prompt, system_prompt)
        model_text = _extract_text_from_ollama_response(raw)
        model_payload = _safe_parse_model_json(model_text)
        analyst_note = model_payload.get("analyst_note", "")
        top_count = len(model_payload.get("top_picks", []) or [])
        summary = (
            analyst_note
            or f"AI выбрал {top_count} объект(ов) из {len(listings)} проанализированных."
        )

        REPORTS_DIR.mkdir(exist_ok=True)
        ts = time.strftime("%Y-%m-%d_%H%M%S")
        safe_name = region_name.lower().replace(" ", "_").replace("и", "i")
        filename = f"ai_report_{safe_name}_{ts}.html"
        report_path = REPORTS_DIR / filename
        report_path.write_text(_format_html_report(region_name, model_payload), encoding="utf-8")

        return AIAnalysisResult(
            summary=summary,
            report_path=str(report_path),
            raw_response=model_payload,
        )
    except Exception as exc:
        return AIAnalysisResult(
            summary=f"AI-анализ не выполнен: {exc}",
            report_path=None,
            error=str(exc),
        )
