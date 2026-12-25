import logging
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import SearchRequest, SearchResponse
from app.services.embedding_service import EmbeddingError
from app.services.search_service import SearchService

logger = logging.getLogger(__name__)
router = APIRouter()
APP_DIRECTORY = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(APP_DIRECTORY / "templates"))


@lru_cache
def get_search_service() -> SearchService:
    return SearchService()


def _search_with_errors(
    request: SearchRequest,
    session: Session,
    search_service: SearchService,
) -> SearchResponse:
    try:
        return search_service.search(request, session)
    except ValidationError as error:
        raise HTTPException(
            status_code=422,
            detail="The query produced invalid search filters",
        ) from error
    except EmbeddingError as error:
        raise HTTPException(
            status_code=503,
            detail="Search embeddings are temporarily unavailable",
        ) from error
    except SQLAlchemyError as error:
        logger.error(
            "property_search_database_failed",
            extra={"error_type": type(error).__name__},
        )
        raise HTTPException(
            status_code=503,
            detail="Property search is temporarily unavailable",
        ) from error


@router.post("/api/v1/search", response_model=SearchResponse)
def search_api(
    request: SearchRequest,
    session: Annotated[Session, Depends(get_db)],
    search_service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    return _search_with_errors(request, session, search_service)


@router.get("/", response_class=HTMLResponse)
def search_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context={"query": "", "results": [], "filters": None, "error": None},
    )


@router.post("/search", response_class=HTMLResponse)
def search_form(
    request: Request,
    query: Annotated[str, Form(min_length=3, max_length=500)],
    session: Annotated[Session, Depends(get_db)],
    search_service: Annotated[SearchService, Depends(get_search_service)],
) -> HTMLResponse:
    try:
        response = _search_with_errors(
            SearchRequest(query=query),
            session,
            search_service,
        )
        return templates.TemplateResponse(
            request=request,
            name="search.html",
            context={
                "query": response.query,
                "results": response.results,
                "filters": response.filters.model_dump(exclude_none=True),
                "error": None,
            },
        )
    except HTTPException as error:
        return templates.TemplateResponse(
            request=request,
            name="search.html",
            context={"query": query, "results": [], "filters": None, "error": error.detail},
            status_code=error.status_code,
        )
