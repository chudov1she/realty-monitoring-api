# Realty Monitoring API

FastAPI-сервис для мониторинга объявлений недвижимости. Сбор данных выполняется только по расписанию через APScheduler. Каждый запуск сохраняется в истории, новые объекты дедуплицируются в SQLite, отчеты формируются в Excel/HTML и отправляются на email.

## Возможности

- Плановый запуск мониторинга через встроенный scheduler.
- Хранение истории запусков (`started/success/failed`) с метриками и деталями.
- Защита API-ручек фиксированным Bearer-токеном.
- Дедупликация объявлений в SQLite.
- Генерация Excel и интерактивной карты + email-рассылка.

## Быстрый старт

### 1) Установка

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 2) Настройка

Скопируйте `.env.example` в `.env` и заполните обязательные параметры:

- `API_AUTH_TOKEN` — токен для обращения к API.
- `API_USER`, `API_TOKEN` — доступ к ads-api.ru.
- `EMAIL_SENDER`, `EMAIL_PASSWORD`, `RECIPIENT_EMAIL` — почтовая отправка.
- `SCHEDULE_TIMES` — список времен в формате `["08:00","20:00"]`.

Поисковые фильтры, время запусков и получатели писем хранятся в SQLite (таблица `app_settings`) и обновляются через API. Регионы фиксированы в коде (Санкт-Петербург и Москва) и не редактируются через API.

### 3) Запуск API

```bash
python src/main.py
```

или напрямую:

```bash
uvicorn app:app --app-dir src --host 0.0.0.0 --port 8000
```

## API

Все ручки требуют заголовок:

`Authorization: Bearer <API_AUTH_TOKEN>`

- `GET /api/health` — состояние сервиса и планировщика.
- `GET /api/runs/latest` — последний запуск.
- `GET /api/runs?limit=20&offset=0` — список запусков.
- `GET /api/runs/{run_id}` — детали запуска.
- `GET /api/settings/search` — текущие поисковые параметры.
- `PUT /api/settings/search` — полное обновление поисковых параметров.
- `POST /api/settings/search/categories/{category_id}/exclude-keywords` — добавить ключевое слово-исключение для категории.
- `DELETE /api/settings/search/categories/{category_id}/exclude-keywords/{keyword}` — удалить ключевое слово-исключение.
- `POST /api/settings/search/schedule-times` — добавить время запуска.
- `DELETE /api/settings/search/schedule-times/{run_time}` — удалить время запуска.
- `POST /api/settings/search/weekdays` — включить день недели (`mon..sun`).
- `DELETE /api/settings/search/weekdays/{weekday}` — выключить день недели.
- `POST /api/settings/search/recipients` — добавить получателя писем.
- `DELETE /api/settings/search/recipients/{recipient_email}` — удалить получателя.

## Docker

```bash
docker build -t realty-monitoring-api .
docker run --env-file .env -p 8000:8000 realty-monitoring-api
```

## Структура

- `src/app.py` — FastAPI приложение и lifecycle.
- `src/scheduler.py` — APScheduler и cron-триггеры.
- `src/services/run_service.py` — основной pipeline мониторинга.
- `src/api/` — ручки и auth dependency.
- `src/database.py` — модели `listings` и `run_history`.
- `src/settings.py` — централизованные настройки через `pydantic-settings`.