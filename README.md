# Realty Monitoring API

FastAPI-сервис для мониторинга коммерческой недвижимости и торгов (`torgi.gov.ru`) с AI-анализом (Ollama), картой, Excel-отчётами и email-рассылкой.

## Что умеет

- Мониторинг `ads-api.ru` по Москве и Санкт-Петербургу.
- Дедупликация новых объявлений в SQLite.
- AI-анализ по ТЗ (JSON-структура, стратегии, red flags, score).
- Генерация:
  - Excel отчёта по объявлениям,
  - интерактивной карты с AI-попапами,
  - HTML AI-отчёта.
- Мониторинг `torgi.gov.ru` (нежилые лоты), отдельный XLS + отдельные AI-отчёты по `sale`/`rent`.
- API для админки: гибкие фильтры, расписание, получатели, AI и torgi-параметры.
- Плановый запуск через APScheduler и история прогонов в БД.

## Стек

- Python, FastAPI, Uvicorn
- SQLAlchemy (SQLite)
- APScheduler
- Pandas + Openpyxl
- Folium
- Requests/HTTPX

## Быстрый старт

### 1) Установка

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 2) Настройка

```bash
copy .env.example .env
```

Заполните в `.env` минимум:

- `API_AUTH_TOKEN`
- `API_USER`, `API_TOKEN` (ads-api)
- `EMAIL_SENDER`, `EMAIL_PASSWORD`, `RECIPIENT_EMAIL`
- `OLLAMA_ENABLED=true`
- `OLLAMA_CHAT_URL`, `OLLAMA_API_KEY`, `OLLAMA_MODEL`
- `TORGI_ENABLED=true` (если нужен мониторинг торгов)

### 3) Запуск API

```bash
venv\Scripts\python.exe src\main.py
```

По умолчанию: `http://localhost:8000`.

## Запуск проверок и реальных прогонов

### Полный smoke-тест

```bash
venv\Scripts\python.exe tests\smoke_test.py
```

### Моментальный реальный прогон (без ожидания расписания)

```bash
venv\Scripts\python.exe tests\run_now.py
```

Сценарий берёт реальные данные `ads-api`, делает AI-анализ, формирует карту/Excel и отправляет письмо.

### Разовая отправка тестового письма

```bash
venv\Scripts\python.exe tests\send_real_email_now.py
```

## Авторизация API

Все `/api/*` ручки защищены Bearer-токеном:

`Authorization: Bearer <API_AUTH_TOKEN>`

## API: здоровье и история запусков

- `GET /api/health`
- `GET /api/runs`
- `GET /api/runs/latest`
- `GET /api/runs/{run_id}`

Torgi:

- `POST /api/torgi/runs/trigger`
- `GET /api/torgi/runs`
- `GET /api/torgi/runs/latest`
- `GET /api/torgi/runs/{run_id}`

## API: runtime-настройки поиска

- `GET /api/settings/search`
- `PUT /api/settings/search`
- `POST /api/settings/search/categories/{category_id}/exclude-keywords`
- `DELETE /api/settings/search/categories/{category_id}/exclude-keywords/{keyword}`
- `POST /api/settings/search/schedule-times`
- `DELETE /api/settings/search/schedule-times/{run_time}`
- `POST /api/settings/search/weekdays`
- `DELETE /api/settings/search/weekdays/{weekday}`
- `POST /api/settings/search/recipients`
- `DELETE /api/settings/search/recipients/{recipient_email}`

## API: фильтры для админ-панели

- `GET /api/settings/filters`
- `GET /api/settings/filters/schema`
- `PUT /api/settings/filters`
- `PATCH /api/settings/filters/price`
- `PATCH /api/settings/filters/area/{category_id}`
- `PATCH /api/settings/filters/keywords/{category_id}`
- `PATCH /api/settings/filters/ai`
- `PATCH /api/settings/filters/ai-prompts`
- `PATCH /api/settings/filters/torgi`
- `PATCH /api/settings/filters/schedule`
- `PATCH /api/settings/filters/recipients`

### Какие фильтры доступны

- Цена: `price_min`, `price_max`
- AI: `ai_enabled`, `ai_min_score`
- AI prompts: `ai_system_prompt`, `ai_user_prompt_template`, `torgi_ai_system_prompt`, `torgi_ai_sale_prompt_template`, `torgi_ai_rent_prompt_template`
- Torgi: `torgi_enabled`, `torgi_region_codes`, `torgi_transaction_type` (`all|sale|rent`)
- Поиск: площади/стоп-слова/типы зданий по категориям
- Расписание: `schedule_times`, `active_weekdays`
- Email: список получателей

## Docker

```bash
docker build -t realty-monitoring-api .
docker run --env-file .env -p 8000:8000 realty-monitoring-api
```

## Структура проекта

- `src/app.py` — FastAPI app + lifecycle
- `src/main.py` — entrypoint uvicorn
- `src/scheduler.py` — планировщик
- `src/services/run_service.py` — основной ads pipeline
- `src/services/torgi_run_service.py` — torgi pipeline
- `src/ai_analyzer.py` — AI-анализ объявлений
- `src/torgi_ai_analyzer.py` — AI-анализ торгов
- `src/map_generator.py` — карта и AI-попапы
- `src/excel_generator.py` — Excel по объявлениям
- `src/torgi_excel_generator.py` — Excel по торгам
- `src/api/` — роуты и auth dependency
- `src/search_settings_store.py` — runtime-конфиг в БД
- `src/database.py` — модели и операции БД

## Примечания

- При сетевых ограничениях доступ к `ads-api`, `torgi.gov.ru`, `ollama.com` может зависеть от IP/гео.
- Для тестов с реальными внешними API рекомендуется запуск с РФ IP/VPN.