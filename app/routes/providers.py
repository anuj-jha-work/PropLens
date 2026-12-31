import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.routes.account import current_user, is_admin, verify_csrf
from app.routes.search import templates

router = APIRouter()


@router.post("/admin/providers/rentcast", response_class=HTMLResponse)
def rentcast_preview(request: Request, session: Annotated[Session, Depends(get_db)], csrf: Annotated[str, Form()], city: Annotated[str, Form(min_length=2, max_length=80)], state: Annotated[str, Form(min_length=2, max_length=2)]):
    user = current_user(request, session)
    verify_csrf(request, csrf)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required")
    key = get_settings().rentcast_api_key
    if not key:
        raise HTTPException(status_code=503, detail="RentCast API key is not configured")
    if not re.fullmatch(r"[A-Za-z]{2}", state):
        raise HTTPException(status_code=422, detail="Use a two-letter US state code")
    try:
        response = httpx.get(
            "https://api.rentcast.io/v1/listings/rental/long-term",
            params={"city": city.strip(), "state": state.upper(), "status": "Active", "limit": 10},
            headers={"X-Api-Key": key.get_secret_value(), "Accept": "application/json"},
            timeout=12.0, follow_redirects=False,
        )
        response.raise_for_status()
        records = response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=502, detail="Unable to retrieve listings from RentCast") from error
    if not isinstance(records, list):
        raise HTTPException(status_code=502, detail="Unexpected RentCast response")
    homes = [{"address": str(item.get("formattedAddress") or "Address unavailable")[:250], "price": item.get("price"), "bedrooms": item.get("bedrooms"), "bathrooms": item.get("bathrooms"), "property_type": str(item.get("propertyType") or "")[:100]} for item in records[:10] if isinstance(item, dict)]
    return templates.TemplateResponse(request=request, name="provider_results.html", context={"homes": homes, "city": city, "state": state.upper()})
