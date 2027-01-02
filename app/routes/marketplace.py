from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ValidationError,
    field_validator,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import (
    Inquiry,
    ListingReport,
    ListingSubmission,
    Property,
    SavedSearch,
    User,
)
from app.routes.account import csrf_token, current_user, is_admin, verify_csrf
from app.routes.search import templates
from app.schemas import (
    Amenity,
    Furnishing,
    PropertyType,
    QueryFilters,
    validate_plain_text,
)
from app.services.embedding_service import get_embedding_service

router = APIRouter()


class ListingInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=5, max_length=160)
    city: str = Field(min_length=2, max_length=80)
    locality: str = Field(min_length=2, max_length=100)
    property_type: PropertyType
    bedrooms: int = Field(ge=1, le=10)
    bathrooms: int = Field(ge=1, le=10)
    rent: int = Field(ge=1, le=10_000_000)
    area_sqft: int = Field(ge=1, le=100_000)
    furnishing: Furnishing
    amenities: list[Amenity] = Field(default_factory=list, max_length=8)
    description: str = Field(min_length=20, max_length=1200)
    image_url: HttpUrl | None = None

    @field_validator("title", "city", "locality", "description")
    @classmethod
    def listing_text_is_safe(cls, value: str, info) -> str:
        return validate_plain_text(value, multiline=info.field_name == "description")

    @field_validator("image_url")
    @classmethod
    def image_must_use_https(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is not None and value.scheme != "https":
            raise ValueError("Image URL must use HTTPS")
        return value


def uid() -> str:
    return uuid4().hex


def listing_form_payload(form) -> dict[str, Any]:
    """Only persist fields that belong to the public listing input schema."""
    payload: dict[str, Any] = {
        key: form.get(key) for key in ListingInput.model_fields if key not in {"amenities", "image_url"}
    }
    payload["amenities"] = form.getlist("amenities")
    payload["image_url"] = form.get("image_url") or None
    return payload


def cleaned_message(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) < 5:
        raise HTTPException(status_code=422, detail="Please enter at least five characters")
    try:
        return validate_plain_text(cleaned, multiline=True)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="The message contains invalid characters") from error


def dashboard_context(request: Request, session: Session, user: User) -> dict:
    submissions = session.scalars(select(ListingSubmission).where(ListingSubmission.owner_id == user.id).order_by(ListingSubmission.created_at.desc())).all()
    inquiries = session.execute(select(Inquiry, User, ListingSubmission).join(User, User.id == Inquiry.sender_id).join(ListingSubmission, ListingSubmission.id == Inquiry.listing_id).where(ListingSubmission.owner_id == user.id).order_by(Inquiry.created_at.desc())).all()
    sent = session.execute(select(Inquiry, ListingSubmission).join(ListingSubmission, ListingSubmission.id == Inquiry.listing_id).where(Inquiry.sender_id == user.id).order_by(Inquiry.created_at.desc())).all()
    pending = session.scalars(select(ListingSubmission).where(ListingSubmission.status == "pending").order_by(ListingSubmission.created_at.desc())).all() if is_admin(user) else []
    reports = session.scalars(select(ListingReport).where(ListingReport.resolved.is_(False)).order_by(ListingReport.created_at.desc())).all() if is_admin(user) else []
    saved_searches = session.scalars(select(SavedSearch).where(SavedSearch.user_id == user.id).order_by(SavedSearch.created_at.desc())).all()
    stats = {"properties": session.scalar(select(func.count()).select_from(Property)), "pending": len(pending), "reports": len(reports)} if is_admin(user) else {}
    settings = get_settings()
    return {"user": user, "first_name": user.name.split()[0] if user.name.strip() else "there", "admin": is_admin(user), "csrf": csrf_token(request), "submissions": submissions, "inquiries": inquiries, "sent": sent, "pending": pending, "reports": reports, "stats": stats, "saved_searches": saved_searches, "alerts_available": settings.email_alerts_ready, "email_delivery_configured": bool(settings.brevo_api_key and settings.alert_from_email)}


@router.post("/saved-searches")
async def save_search(request: Request, session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    query = str(form.get("query", "")).strip()
    if not 3 <= len(query) <= 500:
        raise HTTPException(status_code=422, detail="Search query must be between 3 and 500 characters")
    values: dict[str, Any] = {key: str(form.get(key)) for key in ("city", "locality", "furnishing", "property_type") if form.get(key)}
    for key in ("bedrooms", "max_rent", "min_area_sqft"):
        if form.get(key):
            try:
                values[key] = int(str(form.get(key)))
            except ValueError as error:
                raise HTTPException(status_code=422, detail="Invalid saved-search filter") from error
    values["amenities"] = form.getlist("amenities")
    try:
        filters = QueryFilters.model_validate(values)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="Invalid saved-search filters") from error
    wants_alerts = form.get("alerts_enabled") == "true"
    if wants_alerts and not get_settings().email_alerts_ready:
        raise HTTPException(status_code=422, detail="Email alerts are not available yet")
    session.add(SavedSearch(id=uid(), user_id=user.id, query=query, filters=filters.model_dump(mode="json"), alerts_enabled=wants_alerts))
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/saved-searches/{search_id}/delete")
def delete_saved_search(request: Request, search_id: str, csrf: Annotated[str, Form()], session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    saved = session.get(SavedSearch, search_id)
    if not saved or saved.user_id != user.id:
        raise HTTPException(status_code=404, detail="Saved search not found")
    session.delete(saved)
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    return templates.TemplateResponse(request=request, name="dashboard.html", context=dashboard_context(request, session, user))


@router.get("/listings/new", response_class=HTMLResponse)
def new_listing(request: Request, session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    return templates.TemplateResponse(request=request, name="listing_form.html", context={"user": user, "csrf": csrf_token(request)})


@router.post("/listings/new")
async def submit_listing(request: Request, session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    payload = listing_form_payload(form)
    try:
        details = ListingInput.model_validate(payload)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="Please check the listing fields and try again") from error
    submission = ListingSubmission(id=uid(), owner_id=user.id, details=details.model_dump(mode="json"), status="pending")
    session.add(submission)
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.get("/listings/{listing_id}/edit", response_class=HTMLResponse)
def edit_listing(request: Request, listing_id: str, session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    listing = session.get(ListingSubmission, listing_id)
    if not listing or listing.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Listing not found")
    return templates.TemplateResponse(request=request, name="listing_form.html", context={"user": user, "csrf": csrf_token(request), "listing": listing})


@router.post("/listings/{listing_id}/edit")
async def update_listing(request: Request, listing_id: str, session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    listing = session.scalar(select(ListingSubmission).where(ListingSubmission.id == listing_id).with_for_update())
    if not listing or listing.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Listing not found")
    payload = listing_form_payload(form)
    try:
        details = ListingInput.model_validate(payload)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="Please check the listing fields and try again") from error
    property_record = session.get(Property, listing_id)
    if property_record is not None:
        session.delete(property_record)
    listing.details = details.model_dump(mode="json")
    listing.status = "pending"
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/admin/listings/{listing_id}/{action}")
def moderate_listing(request: Request, listing_id: str, action: Literal["approve", "reject"], csrf: Annotated[str, Form()], session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    submission = session.scalar(select(ListingSubmission).where(ListingSubmission.id == listing_id).with_for_update())
    if submission is None or submission.status != "pending":
        raise HTTPException(status_code=404, detail="Pending listing not found")
    if action == "approve":
        details = ListingInput.model_validate(submission.details).model_dump(exclude={"image_url"})
        vector = get_embedding_service().embed(details["description"])
        session.add(Property(id=submission.id, embedding=vector, **details))
        submission.status = "approved"
    else:
        submission.status = "rejected"
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/properties/{listing_id}/inquiry")
def create_inquiry(request: Request, listing_id: str, csrf: Annotated[str, Form()], message: Annotated[str, Form(min_length=5, max_length=1000)], session: Annotated[Session, Depends(get_db)], requested_time: Annotated[str | None, Form()] = None):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    listing = session.get(ListingSubmission, listing_id)
    if not listing or listing.status != "approved":
        raise HTTPException(status_code=404, detail="Owner contact is unavailable for this listing")
    if listing.owner_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot inquire about your own listing")
    try:
        when = datetime.fromisoformat(requested_time) if requested_time else None
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Invalid requested viewing time") from error
    if when is not None and (when.tzinfo is None or when <= datetime.now(UTC)):
        raise HTTPException(status_code=422, detail="Please provide a future viewing time with a timezone")
    session.add(Inquiry(id=uid(), listing_id=listing_id, sender_id=user.id, message=cleaned_message(message), requested_time=when))
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/inquiries/{inquiry_id}/{action}")
def respond_inquiry(request: Request, inquiry_id: str, action: Literal["accept", "decline"], csrf: Annotated[str, Form()], session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    inquiry = session.get(Inquiry, inquiry_id)
    listing = session.get(ListingSubmission, inquiry.listing_id) if inquiry else None
    if not inquiry or not listing or listing.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Inquiry not found")
    if inquiry.status != "pending":
        raise HTTPException(status_code=409, detail="This inquiry has already been answered")
    inquiry.status = "accepted" if action == "accept" else "declined"
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/properties/{listing_id}/report")
def report_listing(request: Request, listing_id: str, csrf: Annotated[str, Form()], reason: Annotated[str, Form(min_length=5, max_length=1000)], session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    listing = session.get(ListingSubmission, listing_id)
    if not listing or listing.status != "approved" or not session.get(Property, listing_id):
        raise HTTPException(status_code=404, detail="Reportable owner listing not found")
    session.add(ListingReport(id=uid(), listing_id=listing_id, reporter_id=user.id, reason=cleaned_message(reason)))
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/admin/reports/{report_id}/resolve")
def resolve_report(request: Request, report_id: str, csrf: Annotated[str, Form()], session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    report = session.get(ListingReport, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    report.resolved = True
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/admin/listings/{listing_id}/hide")
def hide_listing(request: Request, listing_id: str, csrf: Annotated[str, Form()], session: Annotated[Session, Depends(get_db)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    listing = session.get(ListingSubmission, listing_id)
    property_record = session.get(Property, listing_id)
    if not listing or listing.status != "approved" or not property_record:
        raise HTTPException(status_code=404, detail="Approved owner listing not found")
    listing.status = "hidden"
    session.delete(property_record)
    session.commit()
    return RedirectResponse("/dashboard", status_code=303)
