from fastapi import APIRouter

from api.routes.health import router as health_router
from api.routes.runs import router as runs_router
from api.routes.search_settings import router as search_settings_router


api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(runs_router)
api_router.include_router(search_settings_router)
