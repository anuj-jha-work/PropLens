import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal, initialize_database
from app.models import Property
from app.services.embedding_service import get_embedding_service

DATA_FILE = Path(__file__).with_name("properties.json")


def seed() -> int:
    properties = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    vectors = get_embedding_service().embed_many(
        [property_record["description"] for property_record in properties]
    )
    rows = [
        {**property_record, "embedding": vector}
        for property_record, vector in zip(properties, vectors, strict=True)
    ]
    initialize_database()
    with SessionLocal.begin() as session:
        statement = insert(Property).values(rows)
        updates = {
            key: getattr(statement.excluded, key)
            for key in (
                "title", "city", "locality", "property_type", "bedrooms",
                "bathrooms", "rent", "area_sqft", "furnishing", "amenities",
                "description", "embedding",
            )
        }
        session.execute(statement.on_conflict_do_update(index_elements=["id"], set_=updates))
    return len(rows)


if __name__ == "__main__":
    count = seed()
    print(f"Seeded {count} synthetic properties.")
