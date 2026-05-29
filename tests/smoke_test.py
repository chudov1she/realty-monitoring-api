"""
Smoke-тест реальной работоспособности всех компонентов проекта.

Запуск:
    cd d:\\Projects\\DmitrySolo\\realty-monitoring-api
    .\\venv\\Scripts\\python tests\\smoke_test.py

Тесты последовательные. Каждый шаг либо PASS / FAIL + подробности.
"""

import sys
import os
import json
import time
import traceback
from pathlib import Path

# UTF-8 вывод на Windows-консоли
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Добавляем src в PYTHONPATH
SRC = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(SRC))

# ─────────────────────────────────────────────────────────────────────────────
PASS  = "\033[92m[PASS]\033[0m"
FAIL  = "\033[91m[FAIL]\033[0m"
SKIP  = "\033[93m[SKIP]\033[0m"
INFO  = "\033[94m[INFO]\033[0m"
SEP   = "─" * 65

results: list[tuple[str, str, str]] = []   # (status, name, detail)


def ok(name: str, detail: str = "") -> None:
    results.append(("PASS", name, detail))
    print(f"{PASS} {name}" + (f" — {detail}" if detail else ""))


def fail(name: str, detail: str = "") -> None:
    results.append(("FAIL", name, detail))
    print(f"{FAIL} {name}" + (f"\n       {detail}" if detail else ""))


def skip(name: str, reason: str = "") -> None:
    results.append(("SKIP", name, reason))
    print(f"{SKIP} {name}" + (f" — {reason}" if reason else ""))


def section(title: str) -> None:
    print(f"\n{SEP}\n  {title}\n{SEP}")


# ═════════════════════════════════════════════════════════════════════════════
# 1. SETTINGS
# ═════════════════════════════════════════════════════════════════════════════
section("1. Настройки (settings.py + .env)")
try:
    # сброс кеша lru_cache если запускается повторно
    from settings import get_settings
    get_settings.cache_clear()
    s = get_settings()

    ok("Settings load", f"app={s.app_name}")

    assert s.api_user,   "API_USER пустой"
    ok("API credentials present")

    assert s.email_sender, "EMAIL_SENDER пустой"
    assert s.email_password, "EMAIL_PASSWORD пустой"
    ok("Email credentials present", f"sender={s.email_sender}")

    assert s.recipient_email, "RECIPIENT_EMAIL пустой"
    ok("Recipient email set", s.recipient_email)

    assert s.ollama_model == "gemma4:31b-cloud", f"Unexpected model: {s.ollama_model}"
    assert "ollama.com" in s.ollama_chat_url, f"Expected cloud URL, got: {s.ollama_chat_url}"
    assert s.ollama_api_key, "OLLAMA_API_KEY пустой"
    ok("Ollama cloud config", f"model={s.ollama_model} url={s.ollama_chat_url}")

    assert s.ollama_enabled, "OLLAMA_ENABLED должен быть true"
    ok("Ollama enabled=True")

    assert s.torgi_enabled, "TORGI_ENABLED должен быть true"
    ok("Torgi enabled=True")

    cats = [c.name for c in s.categories]
    assert "Земельные участки" not in cats, "Земельные участки не должны быть в категориях!"
    ok("Земельные участки убраны из категорий", str(cats))

    assert len(s.regions_config) >= 2, "Ожидаем >= 2 региона"
    ok("Регионы настроены", str(list(s.regions_config.keys())))

except Exception as e:
    fail("Settings", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 2. DATABASE
# ═════════════════════════════════════════════════════════════════════════════
section("2. База данных (SQLite)")
try:
    import database as db

    db.init_db()
    ok("DB init (create_all)")

    session = next(db.get_db())
    count = session.query(db.Listing).count()
    ok("Listings table accessible", f"{count} записей")

    torgi_count = session.query(db.TorgiLot).count()
    ok("TorgiLot table accessible", f"{torgi_count} записей")

    run_count = session.query(db.RunHistory).count()
    ok("RunHistory table accessible", f"{run_count} запусков")

    torgi_run_count = session.query(db.TorgiRunHistory).count()
    ok("TorgiRunHistory table accessible", f"{torgi_run_count} запусков")

    session.close()
except Exception as e:
    fail("Database", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 3. EXCEL генератор (объявления)
# ═════════════════════════════════════════════════════════════════════════════
section("3. Excel-генератор (объявления)")
SAMPLE_LISTINGS = [
    {
        "address": "Санкт-Петербург, Невский пр., 28",
        "area": 120.0,
        "price": 24_000_000.0,
        "price_per_sqm": 200_000.0,
        "description": "Первый этаж, отдельный вход, витрина 8 м.",
        "url": "https://ads-api.ru/test/1",
        "title": "Офисное помещение 120 м²",
        "city": "Санкт-Петербург",
        "category_id": 7,
        "category_name": "Коммерческая недвижимость",
        "category_color": "red",
        "image_url": "",
    },
    {
        "address": "Москва, ул. Арбат, 10",
        "area": 85.0,
        "price": 42_500_000.0,
        "price_per_sqm": 500_000.0,
        "description": "Стрит-ретейл, угловой, два входа, трафик.",
        "url": "https://ads-api.ru/test/2",
        "title": "Торговое помещение 85 м²",
        "city": "Москва",
        "category_id": 7,
        "category_name": "Коммерческая недвижимость",
        "category_color": "red",
        "image_url": "",
    },
]

try:
    from excel_generator import create_excel_report
    path = create_excel_report(SAMPLE_LISTINGS, city="Тест")
    assert path and Path(path).exists(), "Файл не создан"
    ok("Excel report created", str(path))
except Exception as e:
    fail("Excel generator", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 4. КАРТА (folium)
# ═════════════════════════════════════════════════════════════════════════════
section("4. Генератор карты (folium)")
try:
    from map_generator import create_map_report
    ALL_ADS_DATA = [
        {
            "url": "https://ads-api.ru/test/1",
            "coords": {"lat": "59.9355", "lng": "30.3200"},
            "image_url": "",
        },
        {
            "url": "https://ads-api.ru/test/2",
            "coords": {"lat": "55.7512", "lng": "37.5802"},
            "image_url": "",
        },
    ]
    map_path = create_map_report(SAMPLE_LISTINGS, ALL_ADS_DATA, city="Санкт-Петербург")
    assert map_path and Path(map_path).exists(), "Карта не создана"
    ok("Map HTML created", str(map_path))
except Exception as e:
    fail("Map generator", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 5. TORGI EXCEL генератор
# ═════════════════════════════════════════════════════════════════════════════
section("5. Torgi Excel-генератор")
SAMPLE_TORGI_LOTS = [
    {
        "lot_code": "TEST-001",
        "lot_name": "Нежилое помещение 1 этаж",
        "address": "Санкт-Петербург, Невский пр., 50",
        "area": 95.0,
        "description": "Нежилое помещение. Состояние — требует ремонта. Отдельный вход.",
        "transaction_type": "sale",
        "start_price": 9_500_000.0,
        "price_per_sqm": 100_000.0,
        "deposit": 950_000.0,
        "bidding_end_time": "2026-06-10T12:00:00",
        "url": "https://torgi.gov.ru/new/public/lots/lot/12345/view",
        "city": "Санкт-Петербург",
    },
    {
        "lot_code": "TEST-002",
        "lot_name": "Аренда нежилого помещения",
        "address": "Москва, ул. Тверская, 15",
        "area": 120.0,
        "description": "Нежилое помещение на 1 этаже. Отдельный вход. Аренда городского имущества.",
        "transaction_type": "rent",
        "start_price": 60_000.0,
        "price_per_sqm": round(60_000 / 12 / 120, 2),
        "deposit": 6_000.0,
        "bidding_end_time": "2026-06-15T10:00:00",
        "url": "https://torgi.gov.ru/new/public/lots/lot/99999/view",
        "city": "Москва",
    },
]

try:
    from torgi_excel_generator import create_torgi_excel_report
    path = create_torgi_excel_report(SAMPLE_TORGI_LOTS)
    assert path and Path(path).exists(), "Torgi Excel не создан"
    ok("Torgi Excel report created", str(path))
except Exception as e:
    fail("Torgi Excel generator", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 6. TORGI SCRAPER — реальный запрос к torgi.gov.ru
# ═════════════════════════════════════════════════════════════════════════════
section("6. Torgi.gov.ru API (реальный запрос)")
try:
    import httpx
    with httpx.Client(verify=False, timeout=15) as client:
        resp = client.get(
            "https://torgi.gov.ru/new/api/public/lotcards/search",
            params={
                "catCode": "10000001",
                "dynSubjRF": "78,77",
                "byLotStatusCode": "APPLICATIONS,WAITING",
                "pgSize": 5,
                "pgNum": 0,
            },
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
    total = data.get("totalElements", 0)
    content = data.get("content", [])
    ok("torgi.gov.ru API reachable", f"total={total} в базе, вернулось {len(content)} лотов")
    if content:
        first = content[0]
        print(f"  {INFO} Пример лота: {first.get('lotName','?')[:80]}")
        print(f"  {INFO} Статус: {(first.get('lotStatus') or {}).get('name','?')}")

    from torgi_scraper import fetch_torgi_lots
    lots = fetch_torgi_lots()
    ok("torgi_scraper.fetch_torgi_lots()", f"найдено {len(lots)} нежилых лотов за вчера")
    if lots:
        s = lots[0]
        print(f"  {INFO} Первый лот: {s.get('address','?')[:60]}")
        print(f"  {INFO} Тип: {s.get('transaction_type','?')}, цена: {s.get('start_price','?')}")

except (OSError, Exception) as e:
    msg = str(e)
    # Известная проблема: torgi.gov.ru использует нестандартный TLS
    if "SSL" in msg or "EOF" in msg or "SSLError" in msg or "Connect" in msg:
        skip("Torgi scraper", f"torgi.gov.ru SSL/network недоступен из данной сети: {msg[:80]}")
    else:
        fail("Torgi scraper", traceback.format_exc(limit=4))


# ═════════════════════════════════════════════════════════════════════════════
# 7. OLLAMA — реальный запрос к cloud API
# ═════════════════════════════════════════════════════════════════════════════
section("7. Ollama Cloud API (реальный запрос)")
try:
    get_settings.cache_clear()
    s = get_settings()
    import requests as req

    # Сначала проверяем доступность модели
    headers = {"Content-Type": "application/json"}
    if s.ollama_api_key:
        headers["Authorization"] = f"Bearer {s.ollama_api_key}"

    # Короткий тестовый запрос
    body = {
        "model": s.ollama_model,
        "messages": [
            {"role": "user", "content": 'Ответь одним словом: {"status":"ok"}'},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.0},
    }

    print(f"  {INFO} Отправляем тестовый запрос к {s.ollama_chat_url} model={s.ollama_model}")
    t0 = time.time()
    resp = req.post(s.ollama_chat_url, json=body, headers=headers, timeout=60)
    elapsed = round(time.time() - t0, 1)

    if resp.status_code == 200:
        data = resp.json()
        msg = data.get("message", {}) or {}
        content = msg.get("content") or data.get("response", "")
        ok("Ollama cloud responded", f"status=200, {elapsed}s, preview={content[:60]}")
    else:
        fail("Ollama cloud", f"HTTP {resp.status_code}: {resp.text[:200]}")

except Exception as e:
    fail("Ollama cloud", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 8. AI ANALYZER — с реальными данными
# ═════════════════════════════════════════════════════════════════════════════
section("8. AI Analyzer (ads-api объявления)")
try:
    get_settings.cache_clear()
    from ai_analyzer import analyze_listings_with_ai

    print(f"  {INFO} Запускаем AI-анализ {len(SAMPLE_LISTINGS)} объявлений...")
    t0 = time.time()
    result = analyze_listings_with_ai("Тест — Санкт-Петербург", SAMPLE_LISTINGS)
    elapsed = round(time.time() - t0, 1)

    if result.error:
        fail("AI Analyzer ads", f"error={result.error}")
    else:
        ok("AI Analyzer ads", f"{elapsed}s — {result.summary[:80]}")
        if result.report_path:
            ok("AI HTML report created", result.report_path)
        if result.raw_response:
            top = result.raw_response.get("top_picks", [])
            rejected = result.raw_response.get("rejected", [])
            print(f"  {INFO} top_picks={len(top)}, rejected={len(rejected)}")
            if top:
                p = top[0]
                print(f"  {INFO} #1: {p.get('address','')} score={p.get('overall_score','')}")

except Exception as e:
    fail("AI Analyzer ads", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 9. TORGI AI ANALYZER — оба типа
# ═════════════════════════════════════════════════════════════════════════════
section("9. Torgi AI Analyzer (продажа + аренда)")
sale_lots = [l for l in SAMPLE_TORGI_LOTS if l["transaction_type"] == "sale"]
rent_lots = [l for l in SAMPLE_TORGI_LOTS if l["transaction_type"] == "rent"]

try:
    from torgi_ai_analyzer import analyze_torgi_lots

    print(f"  {INFO} Анализируем {len(sale_lots)} лот(а) продажи...")
    t0 = time.time()
    res_sale = analyze_torgi_lots(sale_lots, "sale", "Санкт-Петербург")
    elapsed = round(time.time() - t0, 1)
    if res_sale.error:
        fail("Torgi AI Sale", res_sale.error)
    else:
        ok("Torgi AI Sale", f"{elapsed}s — {res_sale.summary[:80]}")

    print(f"  {INFO} Анализируем {len(rent_lots)} лот(а) аренды...")
    t0 = time.time()
    res_rent = analyze_torgi_lots(rent_lots, "rent", "Москва")
    elapsed = round(time.time() - t0, 1)
    if res_rent.error:
        fail("Torgi AI Rent", res_rent.error)
    else:
        ok("Torgi AI Rent", f"{elapsed}s — {res_rent.summary[:80]}")

except Exception as e:
    fail("Torgi AI Analyzer", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 10. EMAIL — проверка SMTP соединения (без реальной отправки)
# ═════════════════════════════════════════════════════════════════════════════
section("10. SMTP соединение (без отправки письма)")
try:
    import smtplib
    get_settings.cache_clear()
    s = get_settings()

    print(f"  {INFO} Подключение к {s.smtp_server}:{s.smtp_port}...")
    server = smtplib.SMTP(s.smtp_server, s.smtp_port, timeout=10)
    server.starttls()
    server.login(s.email_sender, s.email_password)
    ok("SMTP login successful", f"{s.smtp_server}:{s.smtp_port} user={s.email_sender}")
    server.quit()
except Exception as e:
    fail("SMTP", str(e))


# ═════════════════════════════════════════════════════════════════════════════
# 11. ADS API — реальный запрос к ads-api.ru
# ═════════════════════════════════════════════════════════════════════════════
section("11. Ads-API (ads-api.ru) — реальный запрос")
try:
    import requests as req
    get_settings.cache_clear()
    s = get_settings()
    from datetime import datetime, timedelta

    yesterday = datetime.now() - timedelta(days=1)
    params = {
        "user": s.api_user,
        "token": s.api_token,
        "limit": 5,
        "category_id": 7,
        "date1": yesterday.strftime("%Y-%m-%d 00:00:00"),
        "date2": yesterday.strftime("%Y-%m-%d 23:59:59"),
        "city": "Санкт-Петербург",
        "nedvigimost_type": 1,
    }
    resp = req.get(s.api_url, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if data.get("error"):
        fail("Ads API", f"error={data['error']}")
    else:
        ads = data.get("data", []) or []
        ok("Ads API accessible", f"вернулось {len(ads)} объявлений за вчера (лимит=5)")
        if ads:
            a = ads[0]
            print(f"  {INFO} Пример: {a.get('address','?')[:60]}")
except Exception as e:
    fail("Ads API", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 12. SCHEDULER — проверка регистрации задач
# ═════════════════════════════════════════════════════════════════════════════
section("12. Scheduler (проверка регистрации задач)")
try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    from services.run_service import run_monitoring_job
    from services.torgi_run_service import run_torgi_job

    test_scheduler = BackgroundScheduler()
    test_scheduler.add_job(
        run_monitoring_job,
        trigger=CronTrigger(hour=8, minute=0, day_of_week="mon-sun"),
        id="test-monitoring",
    )
    test_scheduler.add_job(
        run_torgi_job,
        trigger=CronTrigger(hour=9, minute=0, day_of_week="mon-fri"),
        id="test-torgi",
    )
    jobs = test_scheduler.get_jobs()
    ok("Scheduler jobs registered", f"{len(jobs)} задач")
    for j in jobs:
        next_t = getattr(j, "next_run_time", getattr(j, "next_fire_time", "N/A"))
        print(f"  {INFO} job={j.id} next={next_t}")
except Exception as e:
    fail("Scheduler", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# 13. FASTAPI ROUTES — импорт и базовая структура
# ═════════════════════════════════════════════════════════════════════════════
section("13. FastAPI app + роуты")
try:
    from app import app
    routes = [r.path for r in app.routes]
    ok("FastAPI app imports OK", f"{len(routes)} routes")

    expected_prefixes = ["/api/runs", "/api/torgi/runs", "/api/settings/search", "/api/health"]
    for prefix in expected_prefixes:
        matched = any(r.startswith(prefix) for r in routes)
        if matched:
            ok(f"Route prefix: {prefix}")
        else:
            fail(f"Route prefix missing: {prefix}")
except Exception as e:
    fail("FastAPI app", traceback.format_exc(limit=3))


# ═════════════════════════════════════════════════════════════════════════════
# ИТОГОВАЯ СВОДКА
# ═════════════════════════════════════════════════════════════════════════════
print(f"\n{'═'*65}")
print("  ИТОГ")
print(f"{'═'*65}")
passed = sum(1 for r in results if r[0] == "PASS")
failed = sum(1 for r in results if r[0] == "FAIL")
skipped = sum(1 for r in results if r[0] == "SKIP")
total = len(results)

print(f"  Всего: {total}  |  {PASS} {passed}  |  {FAIL} {failed}  |  {SKIP} {skipped}")

if failed:
    print(f"\n  Проваленные тесты:")
    for status, name, detail in results:
        if status == "FAIL":
            print(f"    ✗ {name}")
            if detail:
                for line in detail.strip().split("\n")[:4]:
                    print(f"      {line}")

print()
sys.exit(0 if failed == 0 else 1)
