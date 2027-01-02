import logging
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import ListingSubmission, Property
from app.schemas import QueryFilters, SearchRequest, SearchResponse
from app.services.embedding_service import EmbeddingError
from app.services.search_service import SearchService

logger = logging.getLogger(__name__)
router = APIRouter()
APP_DIRECTORY = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(APP_DIRECTORY / "templates"))


@lru_cache
def get_search_service() -> SearchService:
    return SearchService()


FEATURED_SAMPLE_IDS = ("PROP-001", "PROP-006", "PROP-010")


def _owner_image_urls(session: Session | None, listing_ids: list[str]) -> dict[str, str]:
    """Resolve approved owner photos in one query, without exposing draft images."""
    owner_ids = [item for item in listing_ids if not item.startswith("PROP-")]
    if not owner_ids or session is None:
        return {}
    submissions = session.scalars(
        select(ListingSubmission).where(
            ListingSubmission.id.in_(owner_ids), ListingSubmission.status == "approved"
        )
    ).all()
    return {
        item.id: str(item.details["image_url"])
        for item in submissions
        if item.details.get("image_url")
    }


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
def search_page(request: Request, session: Annotated[Session, Depends(get_db)]) -> HTMLResponse:
    from app.routes.account import login_enabled

    featured: list[Property] = []
    try:
        if session is not None:
            rows = session.scalars(
                select(Property).where(Property.id.in_(FEATURED_SAMPLE_IDS))
            ).all()
            by_id = {item.id: item for item in rows}
            featured = [by_id[item] for item in FEATURED_SAMPLE_IDS if item in by_id]
    except SQLAlchemyError:
        logger.warning("featured_listings_unavailable")
    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context={"query": "", "results": [], "filters": None, "error": None, "featured": featured, "login_enabled": login_enabled(), "signed_in": bool(request.session.get("user_id")), "alerts_available": get_settings().email_alerts_ready, "live_available": bool(get_settings().apish_api_key)},
    )


@router.get("/explore", response_class=HTMLResponse)
def explore_page(
    request: Request,
    query: Annotated[str, Query(min_length=3, max_length=500)],
    session: Annotated[Session, Depends(get_db)],
    search_service: Annotated[SearchService, Depends(get_search_service)],
    city: Annotated[str, Query(max_length=80)] = "",
    max_rent: Annotated[int | None, Query(ge=1, le=10_000_000)] = None,
    bedrooms: Annotated[int | None, Query(ge=1, le=10)] = None,
    amenities: Annotated[list[str] | None, Query()] = None,
    apply_filters: bool = False,
    locality: Annotated[str, Query(max_length=100)] = "",
    min_area_sqft: Annotated[int | None, Query(ge=1, le=100_000)] = None,
    furnishing: str = "",
    property_type: str = "",
) -> HTMLResponse:
    return search_form(
        request, query, session, search_service, city, max_rent, bedrooms,
        amenities, apply_filters, locality, min_area_sqft, furnishing, property_type,
    )


@router.post("/search", response_class=HTMLResponse)
def search_form(
    request: Request,
    query: Annotated[str, Form(min_length=3, max_length=500)],
    session: Annotated[Session, Depends(get_db)],
    search_service: Annotated[SearchService, Depends(get_search_service)],
    city: Annotated[str, Form(max_length=80)] = "",
    max_rent: Annotated[int | None, Form(ge=1, le=10_000_000)] = None,
    bedrooms: Annotated[int | None, Form(ge=1, le=10)] = None,
    amenities: Annotated[list[str] | None, Form()] = None,
    apply_filters: Annotated[bool, Form()] = False,
    locality: Annotated[str, Form(max_length=100)] = "",
    min_area_sqft: Annotated[int | None, Form(ge=1, le=100_000)] = None,
    furnishing: Annotated[str, Form()] = "",
    property_type: Annotated[str, Form()] = "",
) -> HTMLResponse:
    from app.routes.account import csrf_token, login_enabled

    try:
        submitted = {
            "city": city.strip() or None, "max_rent": max_rent,
            "bedrooms": bedrooms, "amenities": amenities or [],
        }
        submitted.update({key: value for key, value in {
            "locality": locality.strip() or None, "min_area_sqft": min_area_sqft,
            "furnishing": furnishing or None, "property_type": property_type or None,
        }.items() if value is not None})
        explicit = submitted if apply_filters else {
            key: value for key, value in submitted.items() if value is not None and value != []
        }
        response = _search_with_errors(
            SearchRequest(query=query, filters=QueryFilters(**explicit)),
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
                "signed_in": bool(request.session.get("user_id")),
                "csrf": csrf_token(request),
                "login_enabled": login_enabled(),
                "alerts_available": get_settings().email_alerts_ready,
                "live_available": bool(get_settings().apish_api_key),
                "image_urls": _owner_image_urls(session, [item.listing_id for item in response.results]),
            },
        )
    except ValidationError:
        return templates.TemplateResponse(
            request=request,
            name="search.html",
            context={"query": query, "results": [], "filters": None, "error": "Invalid search filters.", "alerts_available": get_settings().email_alerts_ready},
            status_code=422,
        )
    except HTTPException as error:
        return templates.TemplateResponse(
            request=request,
            name="search.html",
            context={"query": query, "results": [], "filters": None, "error": error.detail, "alerts_available": get_settings().email_alerts_ready},
            status_code=error.status_code,
        )


@router.get("/properties/{listing_id}", response_class=HTMLResponse)
def property_detail(request: Request, listing_id: str, session: Annotated[Session, Depends(get_db)]) -> HTMLResponse:
    from app.models import ListingSubmission
    from app.routes.account import csrf_token, login_enabled
    from app.services.embedding_service import get_embedding_service
    from app.services.retrieval_service import RetrievalService

    property_record = session.get(Property, listing_id)
    if property_record is None:
        raise HTTPException(status_code=404, detail="Property not found")
    recommendations = []
    try:
        vector = get_embedding_service().embed(property_record.description)
        matches = RetrievalService().search(session, QueryFilters(city=property_record.city), vector, 5)
        recommendations = [item for item, _score in matches if item.id != listing_id][:3]
    except EmbeddingError:
        logger.warning("related_listings_unavailable")
    except SQLAlchemyError:
        session.rollback()
        logger.warning("related_listings_unavailable")
    return templates.TemplateResponse(
        request=request,
        name="property.html",
        context={"property": property_record, "submission": session.get(ListingSubmission, listing_id), "signed_in": bool(request.session.get("user_id")), "login_enabled": login_enabled(), "csrf": csrf_token(request), "recommendations": recommendations},
    )


@router.get("/compare", response_class=HTMLResponse)
def compare_properties(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    listing_id: Annotated[list[str], Query(min_length=1, max_length=32)],
) -> HTMLResponse:
    unique_ids = list(dict.fromkeys(listing_id))
    if not 2 <= len(unique_ids) <= 3:
        raise HTTPException(status_code=422, detail="Select two or three homes to compare")
    properties = [session.get(Property, item) for item in unique_ids]
    if any(item is None for item in properties):
        raise HTTPException(status_code=404, detail="Property not found")
    return templates.TemplateResponse(request=request, name="compare.html", context={"properties": properties, "image_urls": _owner_image_urls(session, unique_ids)})
