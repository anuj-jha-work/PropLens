import json
import logging
import secrets
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.routes import account, alerts, health, marketplace, providers, search


class StructuredLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        for field in ("attempt", "reason", "error_type"):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        return json.dumps(payload)


handler = logging.StreamHandler()
handler.setFormatter(StructuredLogFormatter())
logging.basicConfig(
    level=getattr(logging, get_settings().log_level.upper(), logging.INFO),
    handlers=[handler],
)

app = FastAPI(title="PropLens", version="1.0.0")
settings = get_settings()
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret.get_secret_value() if settings.session_secret else secrets.token_urlsafe(32),
    same_site="lax",
    https_only=settings.public_base_url.startswith("https://"),
    max_age=60 * 60 * 24 * 7,
)
APP_DIRECTORY = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(APP_DIRECTORY / "static")), name="static")
app.include_router(health.router)
app.include_router(search.router)
app.include_router(account.router)
app.include_router(marketplace.router)
app.include_router(alerts.router)
app.include_router(providers.router)
