import uvicorn

from settings import get_settings


if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run("app:app", host=settings.app_host, port=settings.app_port, reload=settings.app_reload)