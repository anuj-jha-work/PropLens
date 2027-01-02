"""A bounded, factual preview of Indian rental listings from API.SH.

This is deliberately separate from the owner-submitted PropLens inventory. We
never store or display third-party descriptions, images or contact information.
"""

from datetime import UTC, datetime
from functools import lru_cache
from math import isfinite
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from app.config import get_settings
from app.routes.search import templates

router = APIRouter()
CITIES = ("Bengaluru", "Delhi", "Gurgaon", "Hyderabad", "Mumbai", "Pune")


def factual_card(item: object) -> dict | None:
    """Keep only factual fields and a safe link back to the original listing."""
    if not isinstance(item, dict) or str(item.get("purpose", "")).lower() != "rent":
        return None
    url = item.get("url")
    parsed = urlparse(url) if isinstance(url, str) else None
    if not parsed or parsed.scheme != "https" or parsed.hostname not in {"99acres.com", "www.99acres.com"}:
        return None
    price = item.get("price")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not isfinite(price) or price <= 0:
        return None
    bedrooms = item.get("bedrooms")
    if isinstance(bedrooms, bool) or not isinstance(bedrooms, int) or not 1 <= bedrooms <= 10:
        bedrooms = None
    area = next(
        (
            value
            for key in ("carpet_sqft", "builtup_sqft", "super_builtup_sqft")
            if (value := item.get(key)) is not None
            and not isinstance(value, bool)
            and isinstance(value, (int, float))
            and isfinite(value)
            and value > 0
        ),
        None,
    )
    return {
        "url": url,
        "price": round(price),
        "bedrooms": bedrooms,
        "area_sqft": round(area) if area is not None else None,
        "locality": str(item.get("locality") or "Locality unavailable")[:100],
        "city": str(item.get("city") or "")[:80],
        "property_type": str(item.get("type") or "Home")[:50],
        "furnishing": str(item.get("furnishing") or "")[:50],
    }


@lru_cache(maxsize=16)
def city_snapshot(city: str, day: str) -> tuple[dict, ...]:
    """Cache one city snapshot per UTC day while this process remains warm."""
    del day  # Part of the cache key; a new UTC day refreshes the snapshot.
    key = get_settings().apish_api_key
    if key is None:
        raise HTTPException(status_code=503, detail="India market preview is not configured")
    try:
        response = httpx.get(
            "https://api.api.sh/99acres/v1/search",
            params={"purpose": "rent", "city": city.lower(), "page": 1},
            headers={"x-api-key": key.get_secret_value(), "accept": "application/json"},
            timeout=30.0,
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=502, detail="India market preview is temporarily unavailable") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise HTTPException(status_code=502, detail="Unexpected property-data response")
    return tuple(card for item in payload["results"][:30] if (card := factual_card(item)) is not None)


@router.get("/live-listings", response_class=HTMLResponse)
def live_listings(
    request: Request,
    city: str = Query(default="Gurgaon", min_length=2, max_length=80),
    bedrooms: int | None = Query(default=None, ge=1, le=10),
    max_rent: int | None = Query(default=None, ge=1, le=10_000_000),
):
    selected_city = next((name for name in CITIES if name.casefold() == city.strip().casefold()), None)
    if selected_city is None:
        raise HTTPException(status_code=422, detail="Choose a supported Indian city")
    homes = city_snapshot(selected_city, datetime.now(UTC).date().isoformat())
    filtered = [home for home in homes if (bedrooms is None or home["bedrooms"] == bedrooms) and (max_rent is None or home["price"] <= max_rent)]
    return templates.TemplateResponse(request=request, name="live_listings.html", context={"homes": filtered, "city": selected_city, "bedrooms": bedrooms, "max_rent": max_rent, "cities": CITIES, "snapshot_count": len(homes)})
