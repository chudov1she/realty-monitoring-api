"""
Парсер API torgi.gov.ru.

Endpoint: GET https://torgi.gov.ru/new/api/public/lotcards/search
Документация: https://torgi.gov.ru/new/swagger-ui.html

Собираем нежилые помещения за вчерашний день по городам СПб и Москва,
разделяем на аренду и продажу.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Any

import ssl
import time as _time
import urllib3
import requests
from requests.adapters import HTTPAdapter

from settings import get_settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_DEVICE_LIKE_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Origin": "https://torgi.gov.ru",
    "Referer": "https://torgi.gov.ru/new/public/lots/reg",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "sec-ch-ua": '"Chromium";v="125", "Google Chrome";v="125", "Not.A/Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
}


def _torgi_get(url: str, params: dict, timeout: int, headers: dict) -> dict:
    """
    GET-запрос к torgi.gov.ru.
    torgi.gov.ru имеет нестандартный TLS (SSLEOFError в urllib3 2.x).
    Пробуем сначала httpx (более совместим с legacy-TLS), потом requests с verify=False.
    """
    request_headers = {**_DEVICE_LIKE_HEADERS, **(headers or {})}

    try:
        import httpx
        with httpx.Client(verify=False, timeout=timeout) as client:
            resp = client.get(url, params=params, headers=request_headers)
            resp.raise_for_status()
            return resp.json()
    except ImportError:
        pass
    except Exception:
        pass

    # fallback: requests + verify=False
    resp = requests.get(
        url,
        params=params,
        timeout=timeout,
        headers=request_headers,
        verify=False,
    )
    resp.raise_for_status()
    return resp.json()

# Коды субъектов РФ (торги): 78 = Санкт-Петербург, 77 = Москва
CITY_BY_REGION_CODE: dict[str, str] = {
    "78": "Санкт-Петербург",
    "77": "Москва",
}

# Код фильтра на UI/API != код субъекта в карточке.
# Наблюдаемая фактическая схема в выдаче:
# - СПб: фильтр 79 -> в лоте 78
# - Москва: фильтр 78 -> в лоте 77
QUERY_REGION_TO_RESPONSE_REGION: dict[str, str] = {
    "79": "78",
    "78": "77",
    "77": "77",
}

# Ключевые слова объектов, которые исключаем, только если лот "чисто жилой".
# Важно: если в карточке одновременно есть признаки нежилого объекта, лот не отбрасываем.
EXCLUDED_RESIDENTIAL_KEYWORDS = (
    "квартир",
    "комнат",
    "жилое помещение",
    "жилой дом",
    "апартамент",
    "дача",
    "садовый дом",
    "машино-мест",
    "машиномест",
    "машино место",
    "парковочн",
    "кладовк",
    "кладовая",
)

# Маркеры нежилого/коммерческого состава лота.
# Нужны как override, чтобы смешанные лоты (жильё + нежилое) не потерять.
NON_RESIDENTIAL_OVERRIDE_KEYWORDS = (
    "нежил",
    "нежилое помещение",
    "здание",
    "сооружен",
    "торгов",
    "офис",
    "склад",
    "павильон",
    "киоск",
    "имущественн комплекс",
    "земельн",
)

# Считаем лот арендой если в названии есть одно из этих слов
RENT_KEYWORDS = ("аренд", "найм", "пользование")


def _is_residential_only_lot(name: str, description: str) -> bool:
    """
    Исключаем лот только когда он состоит из "чисто жилых" сущностей.
    Если есть признаки нежилого объекта, лот оставляем (смешанный состав).
    """
    combined = f"{name} {description}".lower()
    has_residential_marker = any(kw in combined for kw in EXCLUDED_RESIDENTIAL_KEYWORDS)
    if not has_residential_marker:
        return False
    has_non_residential_marker = any(
        kw in combined for kw in NON_RESIDENTIAL_OVERRIDE_KEYWORDS
    )
    return not has_non_residential_marker


def _detect_transaction_type(name: str, description: str, encumbrance: str | None) -> str:
    """Возвращает 'rent' или 'sale'."""
    if encumbrance:
        enc = encumbrance.lower()
        if "аренд" in enc or "пользован" in enc or "найм" in enc:
            return "rent"
        if "продаж" in enc or "отчужден" in enc or "приватиз" in enc:
            return "sale"
    combined = f"{name} {description}".lower()
    if any(kw in combined for kw in RENT_KEYWORDS):
        return "rent"
    return "sale"


def _extract_area(characteristics: list[dict[str, Any]]) -> float | None:
    """Ищет площадь в характеристиках лота."""
    area_keys = ("площадь", "общая площадь", "area")
    for ch in characteristics:
        name_lower = str(ch.get("name", "")).lower()
        if any(k in name_lower for k in area_keys):
            try:
                raw_val = ch.get("value")
                if raw_val in (None, ""):
                    raw_val = ch.get("characteristicValue")
                return float(str(raw_val).replace(",", ".").replace(" ", ""))
            except (ValueError, TypeError):
                pass
    return None


def _build_lot_url(lot_id: str | int) -> str:
    return f"https://torgi.gov.ru/new/public/lots/lot/{lot_id}/(lotInfo:info)?fromRec=false"


def _normalize_region_code(raw_code: Any) -> str:
    code = str(raw_code or "").strip()
    # На некоторых карточках регион приходит как "76.0".
    if code.endswith(".0"):
        code = code[:-2]
    return code


def _extract_region_code(raw: dict[str, Any], address: str) -> str:
    """
    Пытаемся определить код региона из нескольких полей карточки.
    Важно: biddForm.code — это тип торгов (PA), а не регион.
    """
    code = _normalize_region_code((raw.get("subjectRF") or {}).get("code"))
    if code:
        return code

    code = _normalize_region_code(raw.get("subjectRFCode"))
    if code:
        return code

    # Fallback по адресу для кейсов, где код региона отсутствует.
    addr = (address or "").lower()
    if "санкт-петербург" in addr:
        return "78"
    if "москва" in addr:
        return "77"
    return ""


def _extract_address_from_name(name: str) -> str:
    """
    В search-выдаче адрес часто отсутствует отдельным полем и зашит в lotName.
    Примеры: "... по адресу: г. Москва, ул. ...".
    """
    text = (name or "").strip()
    if not text:
        return ""
    m = re.search(r"(?:по\s+адресу|адрес)\s*:\s*(.+)$", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip(" .;")
    return ""


def _extract_publication_date(raw: dict[str, Any]) -> str:
    """
    Дата первой публикации извещения.
    Используем для пост-фильтра окна (вчера+сегодня), т.к. API иногда возвращает
    старые лоты несмотря на publishDateFrom/publishDateTo в запросе.
    """
    return (
        str(raw.get("noticeFirstVersionPublicationDate") or "").strip()
        or str(raw.get("createDate") or "").strip()
    )


def _date_in_window(dt_str: str, date_from: str, date_to: str) -> bool:
    if not dt_str:
        return False
    try:
        normalized = dt_str.replace("Z", "+00:00")
        d = datetime.fromisoformat(normalized).date()
        d_from = datetime.strptime(date_from, "%Y-%m-%d").date()
        d_to = datetime.strptime(date_to, "%Y-%m-%d").date()
        return d_from <= d <= d_to
    except Exception:
        return False


def _parse_lot(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Конвертирует сырой лот API в нормализованный dict."""
    lot_id = str(raw.get("id", ""))
    # lotNumber часто повторяется между разными извещениями, поэтому в БД
    # используем стабильный уникальный ID лота.
    lot_code = lot_id or raw.get("lotNumber") or raw.get("lotName", "")
    name = raw.get("lotName", "")
    description = (raw.get("description") or raw.get("lotDescription") or "").strip()

    if _is_residential_only_lot(name, description):
        return None

    characteristics = raw.get("lotCharacteristics") or raw.get("characteristics") or []
    area = _extract_area(characteristics)

    # Адрес: пробуем несколько полей
    address = (
        raw.get("estateAddress")
        or raw.get("lotAddress")
        or raw.get("address")
        or ""
    ).strip()
    if not address:
        address = _extract_address_from_name(name)
    if not address:
        # Иногда адрес в характеристиках
        for ch in characteristics:
            if "адрес" in str(ch.get("name", "")).lower():
                address = str(ch.get("value") or ch.get("characteristicValue") or "").strip()
                break
    if not address:
        # Последний fallback: не оставляем пустое поле в XLS.
        address = name.strip()

    region_code = _extract_region_code(raw, address)
    city = CITY_BY_REGION_CODE.get(region_code, "")
    if not city and address:
        addr_l = address.lower()
        if "санкт-петербург" in addr_l:
            city = "Санкт-Петербург"
        elif "москва" in addr_l:
            city = "Москва"

    start_price = raw.get("priceMin") or raw.get("startPrice") or 0.0
    try:
        start_price = float(start_price)
    except (ValueError, TypeError):
        start_price = 0.0

    deposit = raw.get("deposit") or 0.0
    try:
        deposit = float(deposit)
    except (ValueError, TypeError):
        deposit = 0.0

    bidding_end_time = raw.get("biddEndTime") or raw.get("biddEndAt") or ""

    encumbrance = None
    enc_list = raw.get("encumbrance") or []
    if isinstance(enc_list, list) and enc_list:
        encumbrance = enc_list[0] if isinstance(enc_list[0], str) else str(enc_list[0])
    elif isinstance(enc_list, str):
        encumbrance = enc_list

    transaction_type = _detect_transaction_type(name, description, encumbrance)

    price_per_sqm: float | None = None
    if area and area > 0 and start_price > 0:
        if transaction_type == "rent":
            # Годовая ставка → за м²/мес
            price_per_sqm = round(start_price / 12 / area, 2)
        else:
            price_per_sqm = round(start_price / area, 2)

    url = _build_lot_url(lot_id)

    return {
        "lot_code": str(lot_code),
        "lot_name": name,
        "address": address,
        "area": area,
        "description": description or name,
        "transaction_type": transaction_type,
        "start_price": start_price,
        "price_per_sqm": price_per_sqm,
        "deposit": deposit,
        "bidding_end_time": bidding_end_time,
        "url": url,
        "city": city,
        "region_code": region_code,
        "publication_date": _extract_publication_date(raw),
        "raw": raw,
    }


def fetch_torgi_lots(
    date_from: str | None = None,
    date_to: str | None = None,
    region_codes: str | None = None,
) -> list[dict[str, Any]]:
    """
    Возвращает нормализованные лоты torgi.gov.ru за указанный период.
    date_from / date_to — строки в формате YYYY-MM-DD (по умолчанию вчера).
    region_codes — коды регионов через запятую (по умолчанию из .env).
    """
    settings = get_settings()

    if not date_from or not date_to:
        # По умолчанию собираем окно "вчера + сегодня".
        today = datetime.now()
        yesterday = today - timedelta(days=1)
        date_from = yesterday.strftime("%Y-%m-%d")
        date_to = today.strftime("%Y-%m-%d")

    region_codes = region_codes or settings.torgi_region_codes  # "78,77"
    region_list = [
        _normalize_region_code(code)
        for code in str(region_codes).split(",")
        if _normalize_region_code(code)
    ]
    if not region_list:
        region_list = ["78", "77"]

    # Важно: используем рабочие параметры, снятые из UI-запроса реестра лотов.
    # По факту catCode=7 + lotStatus работают стабильно, в отличие от старого
    # catCode=10000001, который часто возвращал 0.
    base_params_common: dict[str, Any] = {
        "catCode": "7",
        "lotStatus": "PUBLISHED,APPLICATIONS_SUBMISSION",
        "matchPhrase": "false",
        "byFirstVersion": "true",
        "withFacets": "true",
        "size": settings.torgi_page_size,
        "sort": "firstVersionPublicationDate,desc",
        # Оставляем даты как дополнительный фильтр окна мониторинга.
        "publishDateFrom": f"{date_from}T00:00:00",
        "publishDateTo": f"{date_to}T23:59:59",
        "page": 0,
    }

    all_lots: list[dict[str, Any]] = []
    seen_lot_codes: set[str] = set()
    max_page_retries = max(1, int(settings.torgi_max_page_retries))
    page_delay_seconds = max(0, int(settings.torgi_page_delay_seconds))
    retry_delay_base_seconds = max(1, int(settings.torgi_retry_base_delay_seconds))
    empty_retry_rounds = max(1, int(settings.torgi_empty_result_retry_rounds))
    empty_retry_delay_seconds = max(1, int(settings.torgi_empty_result_retry_delay_seconds))
    total_failures = 0

    def _collect_scope(dyn_subjrf: str, scope_label: str) -> tuple[int, int]:
        nonlocal all_lots, seen_lot_codes
        scope_region_codes = set()
        for code in str(dyn_subjrf).split(","):
            norm = _normalize_region_code(code)
            if not norm:
                continue
            scope_region_codes.add(QUERY_REGION_TO_RESPONSE_REGION.get(norm, norm))
        if not scope_region_codes:
            scope_region_codes = set(region_list)
        page = 0
        total_pages: int | None = None
        collected = 0
        failures = 0

        while True:
            if page > 0 and page_delay_seconds:
                # Естественная пауза между страницами.
                time.sleep(page_delay_seconds)

            params = dict(base_params_common)
            params["dynSubjRF"] = dyn_subjrf
            params["page"] = page

            data: dict[str, Any] | None = None
            for attempt in range(1, max_page_retries + 1):
                try:
                    data = _torgi_get(
                        url=f"{settings.torgi_api_base_url}/search",
                        params=params,
                        timeout=settings.torgi_request_timeout_seconds,
                        headers={"Accept": "application/json"},
                    )
                    break
                except Exception as exc:
                    if attempt < max_page_retries:
                        delay = min(retry_delay_base_seconds * (2 ** (attempt - 1)), 30)
                        print(
                            f"torgi.gov.ru request failed {scope_label} page={page} "
                            f"(attempt {attempt}/{max_page_retries}): {exc}. "
                            f"Retry in {delay}s..."
                        )
                        time.sleep(delay)
                        continue
                    failures += 1
                    print(
                        f"torgi.gov.ru request failed {scope_label} page={page} "
                        f"after {max_page_retries} attempts: {exc}"
                    )

            if data is None:
                # Не роняем весь сбор из-за одной страницы.
                if total_pages is None:
                    break
                page += 1
                if page >= total_pages:
                    break
                continue

            content = data.get("content") or []
            if not content:
                break

            for raw_lot in content:
                parsed = _parse_lot(raw_lot)
                if not parsed:
                    continue
                if parsed.get("region_code") not in scope_region_codes:
                    continue
                if not _date_in_window(
                    str(parsed.get("publication_date") or ""),
                    date_from=date_from,
                    date_to=date_to,
                ):
                    continue
                lot_code = str(parsed.get("lot_code") or "")
                if not lot_code or lot_code in seen_lot_codes:
                    continue
                seen_lot_codes.add(lot_code)
                all_lots.append(parsed)
                collected += 1

            total_pages = (
                data.get("totalPages")
                or (data.get("pageable") or {}).get("totalPages")
                or data.get("totalPage")
                or 1
            )
            page += 1
            if page >= total_pages:
                break

        return collected, failures

    # 1) Основной проход: по каждому региону отдельно.
    for region_code in region_list:
        region_collected, region_failures = _collect_scope(
            dyn_subjrf=region_code,
            scope_label=f"region={region_code}",
        )
        total_failures += region_failures
        print(f"torgi.gov.ru: region={region_code} collected={region_collected}")

    # 2) Страховочный проход: если из-за 503 пришел пустой результат.
    if not all_lots and total_failures > 0:
        combined_codes = ",".join(region_list)
        for round_idx in range(1, empty_retry_rounds + 1):
            print(
                f"torgi.gov.ru: empty result after failures, fallback round "
                f"{round_idx}/{empty_retry_rounds}"
            )
            fallback_collected, fallback_failures = _collect_scope(
                dyn_subjrf=combined_codes,
                scope_label=f"fallback_round={round_idx}",
            )
            total_failures += fallback_failures
            if fallback_collected > 0:
                break
            if round_idx < empty_retry_rounds:
                sleep_for = empty_retry_delay_seconds * round_idx
                print(f"torgi.gov.ru: fallback sleep {sleep_for}s before next round")
                time.sleep(sleep_for)

    # 3) Гарантия: если ошибок было много и данных так и нет — считаем прогон недостоверным.
    if not all_lots and total_failures > 0:
        raise RuntimeError(
            "torgi.gov.ru: failed to collect data after retries/fallback "
            "(multiple 503 errors)."
        )

    print(f"torgi.gov.ru: всего лотов получено {len(all_lots)} (дата: {date_from}…{date_to})")
    return all_lots
