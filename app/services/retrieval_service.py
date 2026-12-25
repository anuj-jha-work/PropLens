from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Property
from app.schemas import QueryFilters


class RetrievalService:
    def search(
        self,
        session: Session,
        filters: QueryFilters,
        query_embedding: list[float],
        limit: int,
    ) -> list[tuple[Property, float]]:
        if len(query_embedding) != get_settings().embedding_dimension:
            raise ValueError("Query embedding dimension does not match the database vector")

        statement = select(
            Property,
            (1 - Property.embedding.cosine_distance(query_embedding)).label("similarity"),
        )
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

        statement = statement.order_by(
            Property.embedding.cosine_distance(query_embedding)
        ).limit(limit)
        return [
            (cast(Property, property_record), max(-1.0, min(1.0, cast(float, score))))
            for property_record, score in session.execute(statement).all()
        ]
