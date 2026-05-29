"""
Оркестратор для торгов torgi.gov.ru:
  1. Скрейп лотов за вчера
  2. Сохраняем новые в БД
  3. Генерируем сводный XLS
  4. AI-анализ для продажи и аренды раздельно
  5. Отправляем письмо с вложениями
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import database as db
from email_sender import send_no_new_listings_email
from search_settings_store import load_search_settings
from settings import get_settings
from torgi_ai_analyzer import TorgiAIResult, analyze_torgi_lots
from torgi_excel_generator import create_torgi_excel_report
from torgi_scraper import fetch_torgi_lots

import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path


def _send_torgi_email(
    recipient_email: str,
    subject: str,
    city: str,
    total_new: int,
    excel_path: Path | str | None,
    ai_sale: TorgiAIResult | None,
    ai_rent: TorgiAIResult | None,
) -> bool:
    settings = get_settings()

    ai_block = ""
    if ai_sale and ai_sale.summary:
        ai_block += f"<p><b>AI (продажа):</b> {ai_sale.summary}</p>"
    if ai_rent and ai_rent.summary:
        ai_block += f"<p><b>AI (аренда):</b> {ai_rent.summary}</p>"

    html_body = f"""
    <html><body>
      <p>Новые лоты городских торгов (нежилые помещения) за
         {datetime.now().strftime('%d.%m.%Y')} — <b>{city}</b>.</p>
      <p>Всего новых лотов: <b>{total_new}</b>.</p>
      {ai_block}
      <p>Сводная таблица XLS и AI-отчёты приложены к письму.</p>
      <br><p>С уважением,<br>Мониторинг торгов</p>
    </body></html>
    """

    msg = MIMEMultipart()
    msg["From"] = settings.email_sender
    msg["To"] = recipient_email
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    def _attach(file_path: str | Path | None, display_name: str | None = None) -> None:
        if not file_path:
            return
        fp = Path(file_path)
        if not fp.exists():
            return
        name = display_name or fp.name
        with open(fp, "rb") as f:
            part = MIMEApplication(f.read(), Name=name)
        part["Content-Disposition"] = f'attachment; filename="{name}"'
        msg.attach(part)

    _attach(excel_path)
    # AI-HTML файлы не прикладываем: только summary в теле письма.

    server = None
    try:
        server = smtplib.SMTP(settings.smtp_server, settings.smtp_port)
        server.starttls()
        server.login(settings.email_sender, settings.email_password)
        server.send_message(msg)
        print(f"Торги: письмо отправлено на {recipient_email}")
        return True
    except Exception as exc:
        print(f"Торги: ошибка отправки письма: {exc}")
        return False
    finally:
        if server:
            server.quit()


def run_torgi_job(send_email: bool = True, return_artifacts: bool = False):
    settings = get_settings()
    db.init_db()
    runtime_config = load_search_settings()

    # Флаг torgi_enabled: runtime config имеет приоритет над .env
    torgi_on = (
        runtime_config.torgi_enabled
        if runtime_config.torgi_enabled is not None
        else settings.torgi_enabled
    )
    if not torgi_on:
        print("Торги: модуль отключён.")
        return -1

    # Коды регионов: runtime config имеет приоритет
    region_codes = runtime_config.torgi_region_codes or settings.torgi_region_codes

    session = next(db.get_db())

    started_at = datetime.now()
    run = db.TorgiRunHistory(
        started_at=started_at.isoformat(),
        status="started",
        total_lots=0,
        new_lots=0,
        emails_sent=0,
    )
    session.add(run)
    try:
        session.commit()
        session.refresh(run)
    except Exception:
        session.rollback()
        raise
    run_id = run.id

    try:
        # ── 1. Скрейп (с учётом runtime region_codes) ─────────────────────
        lots = fetch_torgi_lots(region_codes=region_codes)
        run.total_lots = len(lots)

        # ── 2. Новые лоты в БД ────────────────────────────────────────────
        new_lots: list[dict[str, Any]] = []
        for lot in lots:
            if db.is_torgi_lot_new(session, lot["lot_code"]):
                db.add_torgi_lot(session, lot)
                new_lots.append(lot)

        run.new_lots = len(new_lots)

        recipients = runtime_config.recipient_emails or [settings.recipient_email]
        recipients = [r for r in recipients if r]

        artifacts = {
            "total_lots": len(lots),
            "new_lots": len(new_lots),
            "excel_path": None,
            "ai_sale_summary": None,
            "ai_rent_summary": None,
            "ai_sale_report_path": None,
            "ai_rent_report_path": None,
            "ai_top_picks_for_email": [],
        }

        if not new_lots:
            subj = (
                f"Торги {datetime.now().strftime('%d.%m.%Y')}: новых лотов нет"
            )
            if send_email:
                for recipient in recipients:
                    sent = send_no_new_listings_email(subject=subj, recipient_email=recipient)
                    run.emails_sent += 1 if sent else 0
        else:
            # ── 3. Excel ──────────────────────────────────────────────────
            excel_path = create_torgi_excel_report(new_lots)
            artifacts["excel_path"] = excel_path

            # ── 4. AI раздельно по типу сделки (с учётом transaction_type фильтра) ─
            tx_type = runtime_config.torgi_transaction_type or "all"
            sale_lots = (
                [l for l in new_lots if l.get("transaction_type") == "sale"]
                if tx_type in ("all", "sale")
                else []
            )
            rent_lots = (
                [l for l in new_lots if l.get("transaction_type") == "rent"]
                if tx_type in ("all", "rent")
                else []
            )

            ai_sale: TorgiAIResult | None = None
            ai_rent: TorgiAIResult | None = None
            if sale_lots:
                ai_sale = analyze_torgi_lots(sale_lots, "sale")
            if rent_lots:
                ai_rent = analyze_torgi_lots(rent_lots, "rent")
            artifacts["ai_sale_summary"] = ai_sale.summary if ai_sale else None
            artifacts["ai_rent_summary"] = ai_rent.summary if ai_rent else None
            artifacts["ai_sale_report_path"] = ai_sale.report_path if ai_sale else None
            artifacts["ai_rent_report_path"] = ai_rent.report_path if ai_rent else None

            # Карточки для email формируем только из AI top_picks.
            min_score = runtime_config.ai_min_score
            lots_by_code = {str(l.get("lot_code") or ""): l for l in new_lots}
            lots_by_url = {str(l.get("url") or ""): l for l in new_lots}
            ai_cards: list[dict[str, Any]] = []
            seen_keys: set[str] = set()

            for ai_result in (ai_sale, ai_rent):
                raw = (ai_result.raw_response or {}) if ai_result else {}
                top_picks = raw.get("top_picks") or []
                tx_fallback = "rent" if (ai_result and ai_result.report_type == "rent") else "sale"

                for pick in top_picks:
                    score = int(pick.get("overall_score") or 0)
                    if min_score > 0 and score < min_score:
                        continue

                    lot_code = str(pick.get("lot_code") or "")
                    listing_url = str(pick.get("listing_url") or "")
                    matched = (
                        lots_by_code.get(lot_code)
                        or lots_by_url.get(listing_url)
                    )
                    if not matched:
                        continue

                    dedup_key = lot_code or listing_url
                    if not dedup_key or dedup_key in seen_keys:
                        continue
                    seen_keys.add(dedup_key)

                    ai_cards.append(
                        {
                            "lot_code": matched.get("lot_code"),
                            "lot_name": matched.get("lot_name"),
                            "address": pick.get("address") or matched.get("address"),
                            "area": pick.get("area_m2") or matched.get("area"),
                            "start_price": matched.get("start_price"),
                            "price_per_sqm": (
                                pick.get("price_per_m2")
                                or pick.get("city_rate_final_per_m2")
                                or matched.get("price_per_sqm")
                            ),
                            "bidding_end_time": matched.get("bidding_end_time"),
                            "url": listing_url or matched.get("url"),
                            "transaction_type": matched.get("transaction_type") or tx_fallback,
                            "ai_score": score,
                            "ai_summary": pick.get("summary") or "",
                            "pros": pick.get("pros") or [],
                            "red_flags": pick.get("red_flags") or [],
                            "strategies": pick.get("strategies") or {},
                        }
                    )

            artifacts["ai_top_picks_for_email"] = ai_cards

            # ── 5. Письмо ─────────────────────────────────────────────────
            if send_email:
                subject = (
                    f"Городские торги (нежилые) — {datetime.now().strftime('%d.%m.%Y')} "
                    f"— {len(new_lots)} новых лотов"
                )
                for recipient in recipients:
                    sent = _send_torgi_email(
                        recipient_email=recipient,
                        subject=subject,
                        city="Москва и Санкт-Петербург",
                        total_new=len(new_lots),
                        excel_path=excel_path,
                        ai_sale=ai_sale,
                        ai_rent=ai_rent,
                    )
                    run.emails_sent += 1 if sent else 0

            run.details_json = json.dumps(
                {
                    "new_sale_lots": len(sale_lots),
                    "new_rent_lots": len(rent_lots),
                    "ai_sale_summary": ai_sale.summary if ai_sale else None,
                    "ai_sale_error": ai_sale.error if ai_sale else None,
                    "ai_rent_summary": ai_rent.summary if ai_rent else None,
                    "ai_rent_error": ai_rent.error if ai_rent else None,
                },
                ensure_ascii=False,
            )

        run.status = "success"
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        raise
    finally:
        run.finished_at = datetime.now().isoformat()
        try:
            session.commit()
        except Exception:
            session.rollback()
            raise
        session.close()

    if return_artifacts:
        return run_id, artifacts
    return run_id
