"""
Генератор сводного XLS-отчёта по лотам torgi.gov.ru.

Сводная таблица: адрес, площадь, описание, дата окончания приёма заявок,
ссылка, задаток, тип сделки, цена за кв.м./мес (аренда) или за кв.м. (продажа).
"""
from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

REPORTS_DIR = Path(__file__).parent.parent / "reports"

_HEADER_FILL = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_SALE_FILL = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
_RENT_FILL = PatternFill(start_color="DDEBF7", end_color="DDEBF7", fill_type="solid")
_LINK_FONT = Font(color="0563C1", underline="single")


def _fmt_price(value: float | None, unit: str) -> str:
    if value is None or value == 0:
        return ""
    if value >= 1_000_000:
        return f"{round(value / 1_000_000, 2)} млн руб{unit}"
    if value >= 1_000:
        return f"{round(value / 1_000)} тыс. руб{unit}"
    return f"{int(value)} руб{unit}"


def _fmt_area(area: float | None) -> str:
    if area is None:
        return ""
    return f"{area:g} м²"


def _fmt_date(dt_str: str | None) -> str:
    if not dt_str:
        return ""
    try:
        dt = datetime.datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return dt_str[:16] if dt_str else ""


def _is_valid_url(url: str) -> bool:
    from urllib.parse import urlparse
    try:
        r = urlparse(url)
        return bool(r.scheme and r.netloc)
    except Exception:
        return False


def create_torgi_excel_report(lots: list[dict[str, Any]]) -> Path | None:
    """
    Принимает список нормализованных лотов (из torgi_scraper).
    Возвращает путь к созданному XLS-файлу.
    """
    if not lots:
        print("torgi_excel: нет данных для отчёта.")
        return None

    REPORTS_DIR.mkdir(exist_ok=True)

    rows = []
    for lot in lots:
        t_type = lot.get("transaction_type", "sale")
        area = lot.get("area")
        start_price = lot.get("start_price") or 0.0
        price_per_sqm = lot.get("price_per_sqm")

        if t_type == "rent":
            price_str = _fmt_price(start_price, "/год")
            ppm_str = _fmt_price(price_per_sqm, "/м²/мес") if price_per_sqm else ""
        else:
            price_str = _fmt_price(start_price, "")
            ppm_str = _fmt_price(price_per_sqm, "/м²") if price_per_sqm else ""

        rows.append(
            {
                "Адрес": lot.get("address", ""),
                "Город": lot.get("city", ""),
                "Площадь": _fmt_area(area),
                "Описание": (lot.get("description") or "")[:500],
                "Дата окончания приёма заявок": _fmt_date(lot.get("bidding_end_time")),
                "Ссылка": lot.get("url", ""),
                "Задаток": _fmt_price(lot.get("deposit"), ""),
                "Тип сделки": "Аренда" if t_type == "rent" else "Продажа",
                "Стартовая цена": price_str,
                "Цена за м² (или м²/мес)": ppm_str,
                "Номер лота": lot.get("lot_code", ""),
            }
        )

    df = pd.DataFrame(rows)
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    file_path = REPORTS_DIR / f"torgi_report_{ts}.xlsx"

    df.to_excel(file_path, index=False, engine="openpyxl")

    wb = load_workbook(file_path)
    ws = wb.active

    header = [cell.value for cell in ws[1]]

    # Стиль заголовков
    for cell in ws[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.row_dimensions[1].height = 32

    # Ширина колонок
    col_widths = {
        "Адрес": 40,
        "Город": 18,
        "Площадь": 14,
        "Описание": 55,
        "Дата окончания приёма заявок": 24,
        "Ссылка": 16,
        "Задаток": 16,
        "Тип сделки": 14,
        "Стартовая цена": 20,
        "Цена за м² (или м²/мес)": 22,
        "Номер лота": 18,
    }
    for i, col_name in enumerate(header):
        ws.column_dimensions[get_column_letter(i + 1)].width = col_widths.get(col_name, 16)

    # Определяем колонку ссылки
    try:
        url_col_idx = header.index("Ссылка") + 1
        url_col_letter = get_column_letter(url_col_idx)
    except ValueError:
        url_col_idx = None
        url_col_letter = None

    try:
        type_col_idx = header.index("Тип сделки") + 1
    except ValueError:
        type_col_idx = None

    # Строки данных
    for row_num in range(2, ws.max_row + 1):
        # Цветовая подсветка по типу сделки
        if type_col_idx:
            t_cell = ws.cell(row=row_num, column=type_col_idx)
            fill = _RENT_FILL if t_cell.value == "Аренда" else _SALE_FILL
            for col_idx in range(1, len(header) + 1):
                ws.cell(row=row_num, column=col_idx).fill = fill

        # Гиперссылка
        if url_col_letter:
            cell = ws[f"{url_col_letter}{row_num}"]
            if cell.value and _is_valid_url(str(cell.value)):
                cell.hyperlink = str(cell.value)
                cell.value = "Перейти"
                cell.font = _LINK_FONT

        # Перенос текста для описания
        ws.row_dimensions[row_num].height = 40
        for col_idx in range(1, len(header) + 1):
            ws.cell(row=row_num, column=col_idx).alignment = Alignment(
                vertical="top", wrap_text=True
            )

    wb.save(file_path)
    print(f"torgi Excel-отчёт создан: {file_path}")
    return file_path
