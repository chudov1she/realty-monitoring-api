"""
Генератор интерактивной карты объявлений.
Поддерживает богатые всплывающие карточки с AI-анализом (3 стратегии,
оценка, плюсы/красные флаги) в стиле аналитической карточки.
"""
from __future__ import annotations

import html
import re
import time
from pathlib import Path
from typing import Any

import folium
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

from settings import get_settings

REPORTS_DIR = Path(__file__).parent.parent / "reports"
SPB_CENTER_COORDS = [59.9386, 30.3141]

geolocator = Nominatim(user_agent="realty_parser_project/1.0")
geocode = RateLimiter(geolocator.geocode, min_delay_seconds=1)


# ──────────────────────────────────────────────────────────────────────────────
# Утилиты
# ──────────────────────────────────────────────────────────────────────────────

def _e(text: str) -> str:
    return html.escape(str(text)) if text else ""


def _fix_bs(text: str) -> str:
    return text.replace("\\", "/") if text else ""


def _fmt_price(price: float) -> str:
    if not isinstance(price, (int, float)) or price == 0:
        return "—"
    price = float(price)
    if price >= 1_000_000:
        v = price / 1_000_000
        return f"{v:.1f} млн" if v % 1 else f"{int(v)} млн"
    if price >= 1_000:
        return f"{round(price / 1_000)} т.р."
    return f"{int(price)} руб."


def _fmt_rate(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:.1f}%"


def _cap_color(cap: float | None) -> str:
    if cap is None:
        return "#868e96"
    if cap >= 12:
        return "#2f9e44"
    if cap >= 10:
        return "#5c940d"
    if cap >= 8:
        return "#e67700"
    return "#c92a2a"


def _score_color(score: int | None) -> str:
    if score is None:
        return "#868e96"
    if score >= 8:
        return "#2f9e44"
    if score >= 6:
        return "#e67700"
    return "#c92a2a"


def _norm_address(address: str) -> str:
    """Нормализует адрес для более стабильного сопоставления с AI-ответом."""
    if not address:
        return ""
    value = address.lower()
    replacements = {
        "санкт-петербург": "спб",
        "санкт петербург": "спб",
        "г. ": "",
        "город ": "",
        "проспект": "пр-кт",
        "улица": "ул",
        "дом": "д",
    }
    for src, dst in replacements.items():
        value = value.replace(src, dst)
    value = re.sub(r"[^\w\dа-яё]+", " ", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", " ", value, flags=re.IGNORECASE).strip()
    return value


def _get_coordinates_list(address: str, ad_coords: dict | None) -> list[float] | None:
    if ad_coords and "lat" in ad_coords and "lng" in ad_coords:
        try:
            return [float(ad_coords["lat"]), float(ad_coords["lng"])]
        except (ValueError, TypeError):
            pass
    print(f"  > Геокодирую адрес: {address}")
    try:
        location = geocode(address)
        return [location.latitude, location.longitude] if location else None
    except Exception as exc:
        print(f"Ошибка геокодирования: {exc}")
        return None


# ──────────────────────────────────────────────────────────────────────────────
# Построение HTML-карточки попапа
# ──────────────────────────────────────────────────────────────────────────────

def _strategy_cell(label: str, strat: dict[str, Any] | None, is_sell: bool = False) -> str:
    """Рендерит одну ячейку стратегии (стиль из скриншота)."""
    if not strat or not strat.get("applicable", True):
        return f"""
        <td style="padding:10px 12px; vertical-align:top; border-right:1px solid #f0f0f0; width:33%;">
          <div style="font-size:10px;color:#868e96;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">{label}</div>
          <div style="font-size:12px;color:#adb5bd;font-style:italic;">Нецелесообразно</div>
        </td>"""

    if is_sell:
        gain = strat.get("potential_gain_mln", 0) or 0
        verdict = _e(strat.get("verdict", "")[:80])
        gain_color = "#2f9e44" if gain > 0 else "#c92a2a"
        gain_str = f"+{gain:.1f} млн" if gain > 0 else f"{gain:.1f} млн"
        return f"""
        <td style="padding:10px 12px; vertical-align:top; width:33%;">
          <div style="font-size:10px;color:#868e96;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">{label}</div>
          <div style="font-weight:700;font-size:16px;color:{gain_color};">{gain_str}</div>
          <div style="font-size:11px;color:#868e96;margin-top:2px;">через 2–3 г.</div>
          <div style="font-size:11px;color:#495057;margin-top:5px;">{verdict}</div>
        </td>"""

    cap = strat.get("cap_rate_pct") or strat.get("cap_rate_after_pct")
    monthly = strat.get("monthly_income") or strat.get("monthly_income_after") or 0
    rent_pm2 = strat.get("market_rent_per_m2") or strat.get("market_rent_after_per_m2") or 0
    cap_col = _cap_color(cap)
    verdict = _e(strat.get("verdict", "")[:80])
    monthly_str = _fmt_price(monthly) + "/мес" if monthly else "—"
    rent_str = f"{int(rent_pm2)} р/м²" if rent_pm2 else "—"

    cap_badge = ""
    if cap:
        cap_badge = (
            f'<span style="background:{cap_col};color:white;font-size:11px;'
            f'font-weight:700;padding:2px 8px;border-radius:20px;display:inline-block;'
            f'margin-top:5px;">cap rate {_fmt_rate(cap)}</span>'
        )

    return f"""
    <td style="padding:10px 12px; vertical-align:top; border-right:1px solid #f0f0f0; width:33%;">
      <div style="font-size:10px;color:#868e96;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">{label}</div>
      <div style="font-weight:700;font-size:15px;color:#1a1a2e;">{monthly_str}</div>
      <div style="font-size:11px;color:#868e96;margin-top:1px;">{rent_str} (рынок)</div>
      {cap_badge}
      <div style="font-size:11px;color:#495057;margin-top:5px;">{verdict}</div>
    </td>"""


def _build_rich_popup(ad: dict[str, Any], ai_pick: dict[str, Any] | None, is_rejected: bool = False) -> str:
    """
    Строит HTML-карточку в стиле скриншота.
    ai_pick — данные из top_picks AI-анализа (если есть).
    """
    address = _e(ad.get("address", ""))
    area = ad.get("area", 0) or 0
    price = ad.get("price", 0) or 0
    price_per_sqm = ad.get("price_per_sqm", 0) or 0
    url = ad.get("url", "#")
    description = _e(_fix_bs(ad.get("description", "") or ""))
    image_url = ad.get("image_url", "") or ""

    price_str = _fmt_price(price)
    ppm_str = _fmt_price(price_per_sqm) + "/м²" if price_per_sqm else "—"
    area_str = f"{area:g} м²"

    score: int = 0
    property_type = ""
    condition = ""
    pros: list[str] = []
    red_flags: list[str] = []
    stop_warning = ""
    summary = ""
    negotiation_tip = ""
    strat_as_is: dict | None = None
    strat_ren_rent: dict | None = None
    strat_ren_sell: dict | None = None
    reject_reason = ""

    if ai_pick:
        score = int(ai_pick.get("overall_score") or 0)
        property_type = _e(ai_pick.get("property_type", ""))
        condition = _e(ai_pick.get("condition", ""))
        pros = [_e(p) for p in (ai_pick.get("pros") or [])[:5]]
        red_flags = [_e(f) for f in (ai_pick.get("red_flags") or [])[:5]]
        stop_warning = _e(ai_pick.get("stop_tenant_warning") or "")
        summary = _e(ai_pick.get("summary") or "")
        negotiation_tip = _e(ai_pick.get("negotiation_tip") or "")
        strats = ai_pick.get("strategies") or {}
        strat_as_is = strats.get("rent_as_is")
        strat_ren_rent = strats.get("renovate_and_rent")
        strat_ren_sell = strats.get("renovate_and_sell")
        reject_reason = _e(ai_pick.get("reason") or "")

    score_col = _score_color(score)
    score_html = (
        f'<div style="background:{score_col};color:white;border-radius:10px;'
        f'padding:5px 12px;font-size:15px;font-weight:700;white-space:nowrap;'
        f'margin-left:10px;flex-shrink:0;">'
        f'{score}<span style="font-size:10px;opacity:.75;">/10</span></div>'
    )

    # Теги типа и состояния
    tag_style = "font-size:11px;padding:2px 9px;border-radius:20px;white-space:nowrap;"
    type_tag = (
        f'<span style="{tag_style}background:#e7f5ff;color:#1971c2;">{property_type}</span>'
        if property_type else ""
    )
    cond_tag = (
        f'<span style="{tag_style}background:#f8f9fa;color:#495057;">{condition}</span>'
        if condition else ""
    )

    # Предупреждение о стоп-арендаторе
    stop_html = ""
    if stop_warning:
        stop_html = (
            f'<div style="background:#fff5f5;border-left:3px solid #c92a2a;'
            f'padding:7px 10px;font-size:12px;color:#c92a2a;margin:8px 0;">'
            f'⚠ Стоп-арендатор: {stop_warning}</div>'
        )

    # Rejected: серая карточка с причиной
    if is_rejected and reject_reason:
        rejected_banner = (
            f'<div style="background:#fff5f5;border-left:3px solid #c92a2a;'
            f'padding:8px 12px;font-size:12px;color:#c92a2a;margin:8px 0;">'
            f'✗ Отклонено: {reject_reason}</div>'
        )
    else:
        rejected_banner = ""

    # Три стратегии
    strat_html = ""
    if ai_pick and not is_rejected:
        strat_html = f"""
        <table style="width:100%;border-collapse:collapse;background:white;margin-top:1px;">
          <tr>
            {_strategy_cell("Сдать AS IS", strat_as_is)}
            {_strategy_cell("Ремонт + аренда", strat_ren_rent)}
            {_strategy_cell("Перепродажа", strat_ren_sell, is_sell=True)}
          </tr>
        </table>"""

    # Плюсы и красные флаги
    tags_html = ""
    if pros or red_flags:
        pro_tags = "".join(
            f'<span style="background:#ebfbee;color:#2b8a3e;font-size:11px;'
            f'padding:3px 9px;border-radius:20px;margin:2px;">{p}</span>'
            for p in pros
        )
        flag_tags = "".join(
            f'<span style="background:#fff5f5;color:#c92a2a;font-size:11px;'
            f'padding:3px 9px;border-radius:20px;margin:2px;">{f}</span>'
            for f in red_flags
        )
        tags_html = (
            f'<div style="padding:8px 12px;display:flex;flex-wrap:wrap;gap:2px;">'
            f'{pro_tags}{flag_tags}</div>'
        )

    # Итоговый вывод
    summary_html = ""
    if summary:
        summary_html = (
            f'<div style="padding:8px 12px;font-size:12px;color:#495057;'
            f'border-top:1px solid #f0f0f0;line-height:1.5;">{summary}</div>'
        )

    # Торг
    tip_html = ""
    if negotiation_tip:
        tip_html = (
            f'<div style="padding:4px 12px 8px;font-size:11px;color:#868e96;">'
            f'💬 {negotiation_tip}</div>'
        )

    # Изображение
    img_html = ""
    if image_url:
        img_html = (
            f'<a href="{image_url}" target="_blank">'
            f'<img src="{image_url}" style="width:100%;max-height:140px;'
            f'object-fit:cover;display:block;"></a>'
        )

    # Описание из объявления
    desc_html = ""
    if description:
        desc_html = f"""
        <div style="border-top:1px solid #f0f0f0;padding:8px 12px;">
          <div style="font-size:10px;color:#adb5bd;text-transform:uppercase;
               letter-spacing:.5px;margin-bottom:4px;">Из объявления</div>
          <div style="font-size:12px;color:#495057;max-height:70px;
               overflow-y:auto;line-height:1.5;">{description[:400]}</div>
        </div>"""

    return f"""
<div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;
     width:520px;border-radius:12px;overflow:hidden;background:white;
     box-shadow:0 4px 24px rgba(0,0,0,.12);">

  {img_html}

  <!-- Заголовок -->
  <div style="padding:14px 14px 10px;border-bottom:1px solid #f0f0f0;
       display:flex;justify-content:space-between;align-items:flex-start;">
    <div style="flex:1;min-width:0;">
      <div style="font-weight:700;font-size:15px;color:#1a1a2e;
           white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{address}</div>
      <div style="margin-top:5px;display:flex;flex-wrap:wrap;gap:5px;">
        {type_tag}{cond_tag}
      </div>
    </div>
    {score_html}
  </div>

  <!-- Метрики -->
  <table style="width:100%;border-collapse:collapse;background:#fafafa;border-bottom:1px solid #f0f0f0;">
    <tr>
      <td style="padding:8px 12px;border-right:1px solid #f0f0f0;width:33%;">
        <div style="font-size:10px;color:#868e96;text-transform:uppercase;letter-spacing:.5px;">Площадь</div>
        <div style="font-weight:700;font-size:16px;color:#1a1a2e;margin-top:1px;">{area_str}</div>
      </td>
      <td style="padding:8px 12px;border-right:1px solid #f0f0f0;width:33%;">
        <div style="font-size:10px;color:#868e96;text-transform:uppercase;letter-spacing:.5px;">Цена/м²</div>
        <div style="font-weight:700;font-size:16px;color:#1a1a2e;margin-top:1px;">{ppm_str}</div>
      </td>
      <td style="padding:8px 12px;width:33%;">
        <div style="font-size:10px;color:#868e96;text-transform:uppercase;letter-spacing:.5px;">Итого</div>
        <div style="font-weight:700;font-size:16px;color:#1a1a2e;margin-top:1px;">{price_str}</div>
      </td>
    </tr>
  </table>

  {rejected_banner}
  {stop_html}
  {strat_html}
  {tags_html}
  {summary_html}
  {tip_html}
  {desc_html}

  <!-- Кнопка -->
  <div style="padding:10px 12px;">
    <a href="{url}" target="_blank"
       style="display:block;background:#228be6;color:white;text-align:center;
              text-decoration:none;padding:9px;border-radius:8px;font-weight:600;
              font-size:13px;letter-spacing:.3px;">
      Перейти к объявлению →
    </a>
  </div>
</div>"""


# ──────────────────────────────────────────────────────────────────────────────
# Кастомный маркер с оценкой
# ──────────────────────────────────────────────────────────────────────────────

def _score_marker(score: int, is_rejected: bool = False) -> folium.DivIcon:
    if is_rejected:
        bg = "#c92a2a"
        label = "1"
    else:
        bg = _score_color(score)
        label = str(score)

    icon_html = (
        f'<div style="'
        f'background:{bg};color:white;border-radius:50%;'
        f'width:36px;height:36px;display:flex;align-items:center;'
        f'justify-content:center;font-weight:700;font-size:14px;'
        f'box-shadow:0 2px 8px rgba(0,0,0,.35);'
        f'border:2.5px solid white;'
        f'">{label}</div>'
    )
    return folium.DivIcon(html=icon_html, icon_size=(36, 36), icon_anchor=(18, 18))


# ──────────────────────────────────────────────────────────────────────────────
# Легенда карты
# ──────────────────────────────────────────────────────────────────────────────

_LEGEND_HTML = """
<div style="position:fixed;top:12px;left:56px;z-index:9999;
     background:white;border-radius:10px;padding:10px 14px;
     box-shadow:0 2px 12px rgba(0,0,0,.15);font-family:Arial,sans-serif;
     font-size:12px;min-width:170px;">
  <div style="font-weight:700;margin-bottom:8px;color:#1a1a2e;">Оценка AI</div>
  <div style="display:flex;align-items:center;gap:8px;margin-bottom:5px;">
    <div style="background:#2f9e44;border-radius:50%;width:22px;height:22px;
         display:flex;align-items:center;justify-content:center;
         color:white;font-weight:700;font-size:11px;">8</div>
    <span style="color:#495057;">Высокий потенциал</span>
  </div>
  <div style="display:flex;align-items:center;gap:8px;margin-bottom:5px;">
    <div style="background:#e67700;border-radius:50%;width:22px;height:22px;
         display:flex;align-items:center;justify-content:center;
         color:white;font-weight:700;font-size:11px;">6</div>
    <span style="color:#495057;">Умеренный апсайд</span>
  </div>
  <div style="display:flex;align-items:center;gap:8px;margin-bottom:5px;">
    <div style="background:#c92a2a;border-radius:50%;width:22px;height:22px;
         display:flex;align-items:center;justify-content:center;
         color:white;font-weight:700;font-size:11px;">4</div>
    <span style="color:#495057;">Низкий потенциал</span>
  </div>
  <div style="display:flex;align-items:center;gap:8px;">
    <div style="background:#c92a2a;border-radius:50%;width:22px;height:22px;
         display:flex;align-items:center;justify-content:center;
         color:white;font-weight:700;font-size:11px;">1</div>
    <span style="color:#495057;">Отклонено AI / высокий риск</span>
  </div>
</div>"""


# ──────────────────────────────────────────────────────────────────────────────
# Основные публичные функции
# ──────────────────────────────────────────────────────────────────────────────

def create_interactive_map(listings: list[dict], city: str = "") -> Path:
    settings = get_settings()
    map_center = SPB_CENTER_COORDS
    if city and city in settings.regions_config:
        rc = settings.regions_config[city].center_coords
        if isinstance(rc, list) and len(rc) == 2:
            map_center = rc
        elif listings:
            map_center = listings[0]["coords"]
    elif listings:
        map_center = listings[0]["coords"]

    m = folium.Map(location=map_center, zoom_start=11, tiles="CartoDB positron")
    m.get_root().html.add_child(folium.Element(_LEGEND_HTML))

    for loc in listings:
        score = loc.get("score")
        is_rejected = loc.get("is_rejected", False)
        tooltip_text = f"{loc['address']} | score {score}/10"
        folium.Marker(
            location=loc["coords"],
            popup=folium.Popup(loc["popup_html"], max_width=540),
            tooltip=tooltip_text,
            icon=_score_marker(score, is_rejected),
        ).add_to(m)

    REPORTS_DIR.mkdir(exist_ok=True)
    map_path = REPORTS_DIR / f"{time.strftime('%Y-%m-%d_%H%M%S')}.html"
    m.save(map_path)
    print(f"Интерактивная карта создана: {map_path}")
    return map_path


def create_map_report(
    listings: list[dict],
    all_ads_data: list[dict],
    city: str = "",
    ai_top_picks: list[dict] | None = None,
    ai_rejected: list[dict] | None = None,
) -> str | None:
    """
    Создаёт HTML-карту.
    ai_top_picks / ai_rejected — результаты AI-анализа для обогащения попапов.
    """
    if not listings:
        print("Нет данных для создания карты.")
        return None

    REPORTS_DIR.mkdir(exist_ok=True)

    picks_by_addr: dict[str, dict] = {}
    for p in (ai_top_picks or []):
        picks_by_addr[_norm_address(p.get("address", ""))] = p

    rejected_by_addr: dict[str, dict] = {}
    for r in (ai_rejected or []):
        rejected_by_addr[_norm_address(r.get("address", ""))] = r

    print("Подготовка координат для карты...")
    enriched: list[dict] = []

    for ad in listings:
        full_ad = next((x for x in all_ads_data if x.get("url") == ad["url"]), None)
        coords = _get_coordinates_list(
            ad["address"], full_ad.get("coords") if full_ad else None
        )
        if not coords:
            continue

        norm_addr = _norm_address(ad["address"])
        ai_pick = picks_by_addr.get(norm_addr)
        is_rejected = norm_addr in rejected_by_addr

        # Fallback матчинга по включению строк, если точного совпадения нет.
        if ai_pick is None:
            for key, candidate in picks_by_addr.items():
                if norm_addr in key or key in norm_addr:
                    ai_pick = candidate
                    break
        if not is_rejected:
            for key in rejected_by_addr:
                if norm_addr in key or key in norm_addr:
                    is_rejected = True
                    break
        ai_data = ai_pick or (rejected_by_addr.get(norm_addr) if is_rejected else None)

        popup_html = _build_rich_popup(ad, ai_data, is_rejected=is_rejected and not ai_pick)
        score = int(ai_pick.get("overall_score") or 0) if ai_pick else (1 if is_rejected else 0)

        enriched.append(
            {
                "coords": coords,
                "popup_html": popup_html,
                "address": ad["address"],
                "score": score,
                "is_rejected": is_rejected and not ai_pick,
            }
        )

    if not enriched:
        print("Не удалось определить координаты ни для одного объекта.")
        return None

    return str(create_interactive_map(enriched, city=city))
