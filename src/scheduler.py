from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from search_settings_store import load_search_settings
from services.run_service import run_monitoring_job
from settings import get_settings


scheduler = BackgroundScheduler()


def _schedule_job() -> None:
    settings = get_settings()
    runtime_config = load_search_settings()
    schedule_times = runtime_config.schedule_times or settings.schedule_times
    active_weekdays = runtime_config.active_weekdays or settings.default_schedule_weekdays
    day_of_week = ",".join(active_weekdays)
    scheduler.remove_all_jobs()
    if not day_of_week:
        return
    for run_time in schedule_times:
        hour, minute = run_time.split(":")
        scheduler.add_job(
            run_monitoring_job,
            trigger=CronTrigger(
                hour=int(hour),
                minute=int(minute),
                day_of_week=day_of_week,
                timezone=settings.scheduler_timezone,
            ),
            id=f"realty-monitoring-{hour}-{minute}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )


def start_scheduler() -> None:
    if scheduler.running:
        return
    _schedule_job()
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)


def reload_scheduler() -> None:
    if scheduler.running:
        _schedule_job()
