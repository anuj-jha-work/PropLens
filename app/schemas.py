from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


def validate_plain_text(value: str, *, multiline: bool = False) -> str:
    """Reject control bytes that cannot safely be stored or displayed as text."""
    allowed = "\r\n\t" if multiline else ""
    if any((ord(char) < 32 and char not in allowed) or ord(char) == 127 for char in value):
        raise ValueError("Control characters are not allowed")
    return value

Amenity = Literal[
    "parking",
    "metro",
    "gym",
    "lift",
    "balcony",
    "security",
    "power_backup",
    "swimming_pool",
]
PropertyType = Literal["flat", "house", "villa", "studio"]
Furnishing = Literal["unfurnished", "semi_furnished", "furnished"]


class QueryFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    city: str | None = Field(default=None, min_length=1, max_length=80)
    locality: str | None = Field(default=None, min_length=1, max_length=100)
    bedrooms: int | None = Field(default=None, ge=1, le=10)
    max_rent: int | None = Field(default=None, ge=1, le=10_000_000)
    min_area_sqft: int | None = Field(default=None, ge=1, le=100_000)
    furnishing: Furnishing | None = None
    amenities: list[Amenity] = Field(default_factory=list, max_length=8)
    property_type: PropertyType | None = None

    @field_validator("city", "locality")
    @classmethod
    def location_is_plain_text(cls, value: str | None) -> str | None:
        return validate_plain_text(value) if value is not None else None


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    limit: int = Field(default=5, ge=1, le=20)
    filters: QueryFilters | None = None

    @field_validator("query")
    @classmethod
    def query_is_plain_text(cls, value: str) -> str:
        return validate_plain_text(value)


class SearchResult(BaseModel):
    listing_id: str
    title: str
    rent: int
    city: str
    bedrooms: int
    amenities: list[str]
    similarity_score: float = Field(ge=-1, le=1)
    reason: str
    source: str


class SearchResponse(BaseModel):
    query: str
    filters: QueryFilters
    results: list[SearchResult]
    message: str | None = None
    latency_ms: float = Field(ge=0)


class RecommendationFactSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    listing_id: str
    facts: list[Literal[
        "rent", "city", "locality", "bedrooms", "property_type",
        "furnishing", "area_sqft", "amenities",
    ]] = Field(min_length=1, max_length=5)
