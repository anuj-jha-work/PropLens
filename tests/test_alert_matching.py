from datetime import UTC, datetime

from sqlalchemy.dialects import postgresql

from app.models import SavedSearch
from app.routes.alerts import matching_properties


def test_alert_query_targets_only_new_approved_owner_listings():
    class CaptureSession:
        statement = None

        def scalars(self, statement):
            self.statement = statement
            return self

        def all(self):
            return []

    session = CaptureSession()
    saved = SavedSearch(
        id="search-1",
        user_id="user-1",
        query="2 BHK in Gurgaon under 30000",
        filters={"city": "Gurgaon", "bedrooms": 2, "max_rent": 30000, "amenities": []},
        alerts_enabled=True,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert matching_properties(session, saved) == []
    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "JOIN listing_submissions ON listing_submissions.id = properties.id" in sql
    assert "listing_submissions.status =" in sql
    assert "properties.created_at >" in sql
    assert "alert_deliveries.search_id =" in sql
    assert "properties.rent <=" in sql
