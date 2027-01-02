import json
import logging

from pydantic import BaseModel, ConfigDict, Field

from app.models import Property
from app.schemas import QueryFilters, RecommendationFactSelection, SearchResult
from app.services.llm_client import LLMError, get_llm_client

logger = logging.getLogger(__name__)


class RecommendationSelections(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    selections: list[RecommendationFactSelection] = Field(max_length=20)


class RecommendationService:
    def recommend(
        self,
        matches: list[tuple[Property, float]],
        filters: QueryFilters,
    ) -> list[SearchResult]:
        allowed_facts = {
            property_record.id: self._matching_facts(property_record, filters)
            for property_record, _ in matches
        }
        selected = self._select_facts(matches, allowed_facts, filters)
        results = []
        for property_record, score in matches:
            facts = selected.get(property_record.id) or allowed_facts[property_record.id]
            reason = self._render_reason(property_record, facts, filters)
            results.append(
                SearchResult(
                    listing_id=property_record.id,
                    title=property_record.title,
                    rent=property_record.rent,
                    city=property_record.city,
                    bedrooms=property_record.bedrooms,
                    amenities=property_record.amenities,
                    similarity_score=score,
                    reason=f"{reason} Source: {property_record.id}.",
                    source=property_record.id,
                )
            )
        return results

    def _select_facts(
        self,
        matches: list[tuple[Property, float]],
        allowed: dict[str, list[str]],
        filters: QueryFilters,
    ) -> dict[str, list[str]]:
        if not matches:
            return {}
        try:
            llm = get_llm_client()
            if llm is None:
                return {}
            listings = [
                {
                    "listing_id": property_record.id,
                    "city": property_record.city,
                    "locality": property_record.locality,
                    "bedrooms": property_record.bedrooms,
                    "rent": property_record.rent,
                    "property_type": property_record.property_type,
                    "furnishing": property_record.furnishing,
                    "area_sqft": property_record.area_sqft,
                    "amenities": property_record.amenities,
                }
                for property_record, _ in matches
            ]
            prompt = (
                "For each retrieved listing, select up to five fact keys that best explain "
                "its match to the search. Use only keys with non-empty values in that listing. "
                "Do not write prose or add facts. Return a JSON object with a selections "
                "array. Each item needs a listing_id and a facts array.\n"
                f"Filters: {filters.model_dump_json()}\n"
                f"Retrieved listings: {json.dumps(listings)}"
            )
            response = llm.generate(RecommendationSelections, prompt, use_schema=False)
            result: dict[str, list[str]] = {}
            for selection in response.selections:
                if selection.listing_id not in allowed or selection.listing_id in result:
                    raise ValueError("Recommendation referenced an unknown or repeated listing")
                valid: list[str] = list(
                    dict.fromkeys(
                        fact
                        for fact in selection.facts
                        if fact in allowed[selection.listing_id]
                    )
                )
                if valid:
                    result[selection.listing_id] = valid
            return result
        except (LLMError, ValueError):
            logger.warning("recommendation_fallback", extra={"reason": "invalid_llm_output"})
            return {}

    @staticmethod
    def _matching_facts(property_record: Property, filters: QueryFilters) -> list[str]:
        facts: list[str] = []
        if filters.bedrooms is not None:
            facts.append("bedrooms")
        if filters.max_rent is not None:
            facts.append("rent")
        if filters.city:
            facts.append("city")
        if filters.locality:
            facts.append("locality")
        if filters.property_type:
            facts.append("property_type")
        if filters.furnishing:
            facts.append("furnishing")
        if filters.min_area_sqft is not None:
            facts.append("area_sqft")
        if filters.amenities and any(
            amenity in property_record.amenities for amenity in filters.amenities
        ):
            facts.append("amenities")
        return facts

    @staticmethod
    def _render_reason(property_record: Property, facts: list[str], filters: QueryFilters) -> str:
        fragments: list[str] = []
        if "bedrooms" in facts:
            count = property_record.bedrooms
            fragments.append(f"{count} bedroom{'s' if count != 1 else ''}")
        if "city" in facts:
            fragments.append(f"in {property_record.city}")
        if "locality" in facts:
            fragments.append(f"in {property_record.locality}")
        if "property_type" in facts:
            fragments.append(property_record.property_type)
        if "furnishing" in facts:
            fragments.append(property_record.furnishing.replace("_", " "))
        if "area_sqft" in facts:
            fragments.append(f"{property_record.area_sqft} sq ft")
        if "amenities" in facts:
            matched_amenities = [
                amenity
                for amenity in filters.amenities
                if amenity in property_record.amenities
            ]
            if matched_amenities:
                fragments.append(", ".join(matched_amenities))
        if "rent" in facts:
            if filters.max_rent is not None:
                fragments.append(
                    f"₹{property_record.rent:,}/month within your "
                    f"₹{filters.max_rent:,} budget"
                )
            else:
                fragments.append(f"₹{property_record.rent:,}/month")
        if not fragments:
            return "Retrieved by semantic relevance."
        return "Matches on " + ", ".join(fragments) + "."
