"""
Генератор HTML-отчёта по лотам torgi.gov.ru (полный список).
"""
from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any
from html import escape


REPORTS_DIR = Path(__file__).parent.parent / "reports"


def _fmt_number(value: Any, suffix: str = "") -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "—"
    if num.is_integer():
        body = f"{int(num):,}".replace(",", " ")
    else:
        body = f"{num:,.2f}".replace(",", " ").replace(".", ",")
    return f"{body} {suffix}".strip()


def _fmt_dt(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return value


def create_torgi_html_report(lots: list[dict[str, Any]]) -> Path | None:
    """
    Создает HTML-файл с полным списком лотов.
    """
    if not lots:
        return None

    REPORTS_DIR.mkdir(exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    file_path = REPORTS_DIR / f"torgi_full_list_{ts}.html"

    rows: list[str] = []
    for idx, lot in enumerate(lots, start=1):
        tx = "Аренда" if lot.get("transaction_type") == "rent" else "Продажа"
        tx_bg = "#dbeafe" if tx == "Аренда" else "#dcfce7"
        tx_color = "#1e3a8a" if tx == "Аренда" else "#166534"
        rows.append(
            "<tr>"
            f"<td>{idx}</td>"
            f"<td>{escape(str(lot.get('lot_code') or ''))}</td>"
            f"<td>{escape(str(lot.get('lot_name') or ''))}</td>"
            f"<td>{escape(str(lot.get('city') or ''))}</td>"
            f"<td>{escape(str(lot.get('address') or ''))}</td>"
            f"<td>{_fmt_number(lot.get('area'), 'м²')}</td>"
            f"<td>{_fmt_number(lot.get('start_price'), 'руб.')}</td>"
            f"<td>{_fmt_number(lot.get('price_per_sqm'), 'руб./м²')}</td>"
            f"<td>{_fmt_number(lot.get('deposit'), 'руб.')}</td>"
            f"<td><span style='display:inline-block;padding:3px 8px;border-radius:999px;"
            f"background:{tx_bg};color:{tx_color};font-weight:600;'>{tx}</span></td>"
            f"<td>{_fmt_dt(lot.get('bidding_end_time'))}</td>"
            f"<td>{escape(str(lot.get('description') or ''))[:300]}</td>"
            f"<td><a href=\"{escape(str(lot.get('url') or '#'), quote=True)}\" target=\"_blank\">Открыть</a></td>"
            "</tr>"
        )

    html = f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Полный список лотов torgi.gov.ru</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 16px; color: #111827; }}
    h1 {{ margin: 0 0 8px 0; font-size: 22px; }}
    .meta {{ color: #4b5563; margin-bottom: 14px; }}
    .table-wrap {{ overflow-x: auto; border: 1px solid #e5e7eb; border-radius: 10px; }}
    table {{ border-collapse: collapse; width: 100%; min-width: 1400px; }}
    th, td {{ border-bottom: 1px solid #e5e7eb; padding: 8px; vertical-align: top; font-size: 13px; }}
    th {{ background: #f9fafb; position: sticky; top: 0; text-align: left; }}
    tr:hover td {{ background: #f8fbff; }}
    a {{ color: #1d4ed8; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <h1>Полный список лотов torgi.gov.ru</h1>
  <div class="meta">Сформировано: {datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S")} · Всего лотов: {len(lots)}</div>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Код</th>
          <th>Название</th>
          <th>Город</th>
          <th>Адрес</th>
          <th>Площадь</th>
          <th>Стартовая цена</th>
          <th>Цена за м²</th>
          <th>Задаток</th>
          <th>Тип</th>
          <th>Окончание приема</th>
          <th>Описание</th>
          <th>Ссылка</th>
        </tr>
      </thead>
      <tbody>
        {"".join(rows)}
      </tbody>
    </table>
  </div>
</body>
</html>
"""
    file_path.write_text(html, encoding="utf-8")
    print(f"torgi HTML-отчёт создан: {file_path}")
    return file_path

