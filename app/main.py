import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.routes import health, search


class StructuredLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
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
APP_DIRECTORY = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(APP_DIRECTORY / "static")), name="static")
app.include_router(health.router)
app.include_router(search.router)
