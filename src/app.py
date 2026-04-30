from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

import database as db
from api.router import api_router
from scheduler import start_scheduler, stop_scheduler
from settings import get_settings


settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(api_router)
