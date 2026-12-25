from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.config import get_settings
from app.db import Base


class Property(Base):
    __tablename__ = "properties"
    __table_args__ = (
        CheckConstraint("bedrooms > 0", name="ck_properties_bedrooms_positive"),
        CheckConstraint("bathrooms > 0", name="ck_properties_bathrooms_positive"),
        CheckConstraint("rent > 0", name="ck_properties_rent_positive"),
        CheckConstraint("area_sqft > 0", name="ck_properties_area_positive"),
        Index("ix_properties_area_sqft", "area_sqft"),
        Index("ix_properties_bedrooms", "bedrooms"),
        Index("ix_properties_furnishing", "furnishing"),
        Index("ix_properties_rent", "rent"),
        Index("ix_properties_property_type", "property_type"),
        Index("ix_properties_amenities", "amenities", postgresql_using="gin"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    locality: Mapped[str] = mapped_column(String(100), nullable=False)
    property_type: Mapped[str] = mapped_column(String(24), nullable=False)
    bedrooms: Mapped[int] = mapped_column(Integer, nullable=False)
    bathrooms: Mapped[int] = mapped_column(Integer, nullable=False)
    rent: Mapped[int] = mapped_column(Integer, nullable=False)
    area_sqft: Mapped[int] = mapped_column(Integer, nullable=False)
    furnishing: Mapped[str] = mapped_column(String(24), nullable=False)
    amenities: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    description: Mapped[str] = mapped_column(String(1200), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(get_settings().embedding_dimension), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


Index("ix_properties_city_lower", func.lower(Property.city))
Index("ix_properties_locality_lower", func.lower(Property.locality))
