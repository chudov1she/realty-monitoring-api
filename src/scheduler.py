from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from search_settings_store import load_search_settings
from services.run_service import run_monitoring_job
from services.torgi_run_service import run_torgi_job
from settings import get_settings


scheduler = BackgroundScheduler()


def _schedule_monitoring_jobs() -> None:
    settings = get_settings()
    runtime_config = load_search_settings()
    schedule_times = runtime_config.schedule_times or settings.schedule_times
    active_weekdays = runtime_config.active_weekdays or settings.default_schedule_weekdays
    day_of_week = ",".join(active_weekdays)

    for job in scheduler.get_jobs():
        if job.id.startswith("realty-monitoring-"):
            scheduler.remove_job(job.id)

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


def _schedule_torgi_jobs() -> None:
    settings = get_settings()

    for job in scheduler.get_jobs():
        if job.id.startswith("torgi-monitoring-"):
            scheduler.remove_job(job.id)

    if not settings.torgi_enabled:
        return

    for run_time in settings.torgi_schedule_times:
        hour, minute = run_time.split(":")
        scheduler.add_job(
            run_torgi_job,
            trigger=CronTrigger(
                hour=int(hour),
                minute=int(minute),
                day_of_week="mon,tue,wed,thu,fri",  # только будни
                timezone=settings.torgi_scheduler_timezone,
            ),
            id=f"torgi-monitoring-{hour}-{minute}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )


def start_scheduler() -> None:
    if scheduler.running:
        return
    _schedule_monitoring_jobs()
    _schedule_torgi_jobs()
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)


def reload_scheduler() -> None:
    if scheduler.running:
        _schedule_monitoring_jobs()
        _schedule_torgi_jobs()
