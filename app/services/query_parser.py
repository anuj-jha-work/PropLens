import logging
import re

from pydantic import ValidationError

from app.schemas import QueryFilters
from app.services.llm_client import LLMError, get_llm_client

logger = logging.getLogger(__name__)

_CITIES = {
    "gurgaon": "Gurgaon",
    "gurugram": "Gurgaon",
    "delhi": "Delhi",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "mumbai": "Mumbai",
    "pune": "Pune",
    "hyderabad": "Hyderabad",
}
_LOCALITIES = (
    "Golf Course Road",
    "Connaught Place",
    "DLF Phase 3",
    "Cyber City",
    "Sector 56",
    "Hitech City",
    "Gachibowli",
    "Koramangala",
    "Indiranagar",
    "Whitefield",
    "Bandra",
    "Andheri",
    "Wakad",
)
_AMENITY_PATTERNS = {
    "parking": r"\bpark(?:ing)?\b",
    "metro": r"\bmetro(?:\s+station)?\b",
    "gym": r"\bgym(?:nasium)?\b",
    "lift": r"\blift|elevator\b",
    "balcony": r"\bbalcon(?:y|ies)\b",
    "security": r"\bsecurity|gated community\b",
    "power_backup": r"\bpower\s+backup\b",
    "swimming_pool": r"\bswimming\s+pool|pool\b",
}


class QueryParser:
    def __init__(self, use_llm: bool = True) -> None:
        self.use_llm = use_llm

    def parse(self, query: str) -> QueryFilters:
        if self.use_llm:
            try:
                llm = get_llm_client()
                if llm is not None:
                    filters = llm.generate(
                        QueryFilters,
                        "Extract property-search filters from this user request. "
                        "Use null for unspecified scalar filters and [] for amenities. "
                        "Normalize BHK to bedrooms and metro-station wording to metro. "
                        "Return only the schema requested.\n"
                        f"Request: {query}",
                    )
                    logger.info("query_parse_gemini_success")
                    return filters
            except (LLMError, ValidationError):
                logger.warning(
                    "query_parse_fallback",
                    extra={"reason": "invalid_llm_output"},
                )
        return self.parse_deterministically(query)

    @staticmethod
    def parse_deterministically(query: str) -> QueryFilters:
        text = query.casefold()
        values: dict[str, object] = {}

        for alias, city in _CITIES.items():
            if re.search(rf"\b{re.escape(alias)}\b", text):
                values["city"] = city
                break

        for locality in sorted(_LOCALITIES, key=len, reverse=True):
            if re.search(rf"\b{re.escape(locality.casefold())}\b", text):
                values["locality"] = locality
                break

        bedroom = re.search(r"\b(\d{1,2})\s*(?:bhk|bed(?:room)?s?)\b", text)
        if bedroom:
            values["bedrooms"] = int(bedroom.group(1))
            values["property_type"] = "flat"

        rent = re.search(
            r"\b(?:under|below|less than|up to|upto|max(?:imum)?(?: rent)?|budget(?: of)?)"
            r"\s*(?:rs\.?|₹|inr)?\s*([\d,]+)",
            text,
        )
        if rent:
            values["max_rent"] = int(rent.group(1).replace(",", ""))

        area = re.search(
            r"\b(?:at least|min(?:imum)?|over|above)\s+([\d,]+)\s*"
            r"(?:sq\.?\s*ft|sqft|square feet)\b",
            text,
        )
        if area:
            values["min_area_sqft"] = int(area.group(1).replace(",", ""))

        for furnishing in ("semi_furnished", "unfurnished", "furnished"):
            phrase = furnishing.replace("_", r"[\s_-]+")
            if re.search(rf"\b{phrase}\b", text):
                values["furnishing"] = furnishing
                break

        if re.search(r"\bstudio\b", text):
            values["property_type"] = "studio"
        elif re.search(r"\bvilla\b", text):
            values["property_type"] = "villa"
        elif re.search(r"\b(?:independent house|house|bungalow)\b", text):
            values["property_type"] = "house"
        elif re.search(r"\bflat\b|\bapartment\b", text):
            values["property_type"] = "flat"

        values["amenities"] = [
            amenity
            for amenity, pattern in _AMENITY_PATTERNS.items()
            if re.search(pattern, text)
        ]
        return QueryFilters.model_validate(values)
