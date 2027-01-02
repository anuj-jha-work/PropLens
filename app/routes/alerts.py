import logging
import secrets
from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import (
    AlertDailyUsage,
    AlertDelivery,
    ListingSubmission,
    Property,
    SavedSearch,
    User,
)
from app.routes.account import current_user, is_admin, verify_csrf
from app.schemas import QueryFilters

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/admin/email/test", include_in_schema=False)
def send_test_email(
    request: Request,
    csrf: Annotated[str, Form()],
    session: Annotated[Session, Depends(get_db)],
):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Administrator access required")
    settings = get_settings()
    if not settings.brevo_api_key or not settings.alert_from_email:
        raise HTTPException(status_code=503, detail="Email delivery is not configured")
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": settings.brevo_api_key.get_secret_value(),
                    "accept": "application/json",
                },
                json={
                    "sender": {"name": "PropLens", "email": settings.alert_from_email},
                    "to": [{"email": user.email}],
                    "subject": "PropLens email delivery test",
                    "textContent": (
                        "This confirms PropLens can submit an email through its configured "
                        "Brevo sender. No saved-search alert was sent."
                    ),
                },
            )
            response.raise_for_status()
    except httpx.HTTPError:
        logger.warning("admin_email_test_failed")
        raise HTTPException(status_code=502, detail="Test email could not be submitted") from None
    logger.info("admin_email_test_accepted")
    return RedirectResponse("/dashboard?email_test=accepted#moderation", status_code=303)


def matching_properties(session: Session, saved: SavedSearch) -> list[Property]:
    filters = QueryFilters.model_validate(saved.filters)
    already_sent = exists().where(AlertDelivery.search_id == saved.id, AlertDelivery.property_id == Property.id)
    statement = (select(Property).join(ListingSubmission, ListingSubmission.id == Property.id)
                 .where(ListingSubmission.status == "approved", Property.created_at > saved.created_at, ~already_sent))
    if filters.city:
        statement = statement.where(func.lower(Property.city) == filters.city.lower())
    if filters.locality:
        statement = statement.where(func.lower(Property.locality) == filters.locality.lower())
    if filters.bedrooms is not None:
        statement = statement.where(Property.bedrooms == filters.bedrooms)
    if filters.max_rent is not None:
        statement = statement.where(Property.rent <= filters.max_rent)
    if filters.min_area_sqft is not None:
        statement = statement.where(Property.area_sqft >= filters.min_area_sqft)
    if filters.furnishing:
        statement = statement.where(Property.furnishing == filters.furnishing)
    if filters.property_type:
        statement = statement.where(Property.property_type == filters.property_type)
    for amenity in filters.amenities:
        statement = statement.where(Property.amenities.contains([amenity]))
    return list(session.scalars(statement.order_by(Property.created_at, Property.id).limit(10)).all())


@router.post("/internal/alerts/run", include_in_schema=False)
def run_alerts(session: Annotated[Session, Depends(get_db)], authorization: Annotated[str | None, Header()] = None):
    settings = get_settings()
    expected = settings.alerts_worker_token.get_secret_value() if settings.alerts_worker_token else ""
    supplied = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else ""
    if not expected or not supplied or not secrets.compare_digest(expected, supplied):
        raise HTTPException(status_code=403, detail="Invalid worker authorization")
    if not settings.brevo_api_key or not settings.alert_from_email or not settings.public_base_url.startswith("https://"):
        raise HTTPException(status_code=503, detail="Email alerts are not configured")
    # Serialize alert runs across processes so the per-day cap cannot race.
    if not session.scalar(select(func.pg_try_advisory_xact_lock(1_806_121_159))):
        raise HTTPException(status_code=409, detail="An alert run is already in progress")
    today = datetime.now(UTC).date()
    usage = session.get(AlertDailyUsage, today)
    if usage is None:
        usage = AlertDailyUsage(day=today, count=0)
        session.add(usage)
    sent_today = usage.count
    remaining = min(10, max(0, 80 - sent_today))
    if not remaining:
        return {"sent": 0}
    sent = 0
    searches = session.scalars(select(SavedSearch).where(SavedSearch.alerts_enabled.is_(True)).order_by(SavedSearch.created_at).limit(50).with_for_update(skip_locked=True)).all()
    with httpx.Client(timeout=10.0) as client:
        for saved in searches:
            user = session.get(User, saved.user_id)
            if not user:
                continue
            for home in matching_properties(session, saved):
                if sent >= remaining:
                    break
                try:
                    response = client.post(
                        "https://api.brevo.com/v3/smtp/email",
                        headers={"api-key": settings.brevo_api_key.get_secret_value(), "accept": "application/json"},
                        json={"sender": {"name": "PropLens", "email": settings.alert_from_email}, "to": [{"email": user.email}], "subject": "A new home matches your PropLens search", "textContent": f"A new approved owner listing matches your saved filters: {home.title}\n\n{settings.public_base_url.rstrip('/')}/properties/{home.id}\n\nManage or remove this saved search in your dashboard: {settings.public_base_url.rstrip('/')}/dashboard"},
                    )
                    response.raise_for_status()
                except httpx.HTTPError:
                    logger.warning("alert_delivery_failed")
                    # Preserve receipts for emails Brevo accepted earlier in this run.
                    # A retry then skips those pairs instead of sending them twice.
                    usage.count += sent
                    session.commit()
                    raise HTTPException(status_code=502, detail="Email delivery failed; retry later") from None
                session.add(AlertDelivery(search_id=saved.id, property_id=home.id))
                sent += 1
            if sent >= remaining:
                break
    usage.count += sent
    session.commit()
    return {"sent": sent}
