CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS properties (
    id VARCHAR(32) PRIMARY KEY,
    title VARCHAR(160) NOT NULL,
    city VARCHAR(80) NOT NULL,
    locality VARCHAR(100) NOT NULL,
    property_type VARCHAR(24) NOT NULL,
    bedrooms INTEGER NOT NULL CHECK (bedrooms > 0),
    bathrooms INTEGER NOT NULL CHECK (bathrooms > 0),
    rent INTEGER NOT NULL CHECK (rent > 0),
    area_sqft INTEGER NOT NULL CHECK (area_sqft > 0),
    furnishing VARCHAR(24) NOT NULL,
    amenities VARCHAR[] NOT NULL,
    description VARCHAR(1200) NOT NULL,
    embedding vector(384) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_properties_city_lower ON properties (lower(city));
CREATE INDEX IF NOT EXISTS ix_properties_locality_lower ON properties (lower(locality));
CREATE INDEX IF NOT EXISTS ix_properties_bedrooms ON properties (bedrooms);
CREATE INDEX IF NOT EXISTS ix_properties_area_sqft ON properties (area_sqft);
CREATE INDEX IF NOT EXISTS ix_properties_furnishing ON properties (furnishing);
CREATE INDEX IF NOT EXISTS ix_properties_rent ON properties (rent);
CREATE INDEX IF NOT EXISTS ix_properties_property_type ON properties (property_type);
CREATE INDEX IF NOT EXISTS ix_properties_amenities ON properties USING GIN (amenities);
