import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/healthz")
def healthz(session: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.error(
            "health_check_database_failed",
            extra={"error_type": type(error).__name__},
        )
        raise HTTPException(status_code=503, detail="Database is unavailable") from error
    return {"status": "ok"}
