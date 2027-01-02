from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy.dialects import postgresql

from app.models import AlertDailyUsage, AlertDelivery, SavedSearch, User
from app.routes import account, alerts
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


def test_alert_worker_records_accepted_emails_before_reporting_later_failure(monkeypatch):
    usage = AlertDailyUsage(day=datetime.now(UTC).date(), count=0)
    saved = SimpleNamespace(id="search-1", user_id="user-1")
    homes = [SimpleNamespace(id="home-1", title="First"), SimpleNamespace(id="home-2", title="Second")]

    class Session:
        def __init__(self):
            self.committed = False
            self.deliveries = []

        def scalar(self, _statement):
            return True

        def get(self, model, _key):
            if model is AlertDailyUsage:
                return usage
            if model is User:
                return SimpleNamespace(email="renter@example.com")
            raise AssertionError("Unexpected model")

        def scalars(self, _statement):
            return SimpleNamespace(all=lambda: [saved])

        def add(self, item):
            self.deliveries.append(item)

        def commit(self):
            self.committed = True

    class Client:
        count = 0

        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url, **_kwargs):
            self.count += 1
            return httpx.Response(
                201 if self.count == 1 else 500,
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(alerts, "get_settings", lambda: SimpleNamespace(
        alerts_worker_token=SecretStr("worker-token"),
        brevo_api_key=SecretStr("api-key"),
        alert_from_email="sender@example.com",
        public_base_url="https://example.com",
    ))
    monkeypatch.setattr(alerts, "matching_properties", lambda _session, _saved: homes)
    monkeypatch.setattr(alerts.httpx, "Client", Client)
    session = Session()

    with pytest.raises(HTTPException) as error:
        alerts.run_alerts(session, "Bearer worker-token")

    assert error.value.status_code == 502
    assert session.committed is True
    assert usage.count == 1
    assert len(session.deliveries) == 1
    assert isinstance(session.deliveries[0], AlertDelivery)


def test_email_diagnostic_requires_admin_and_targets_only_that_admin(monkeypatch):
    user = SimpleNamespace(email="admin@example.com")
    request = SimpleNamespace(session={"user_id": "admin", "csrf": "valid-token"})
    session = SimpleNamespace(get=lambda _model, _key: user)
    monkeypatch.setattr(account, "settings", SimpleNamespace(admin_emails="nobody@example.com"))

    with pytest.raises(HTTPException) as error:
        alerts.send_test_email(request, "valid-token", session)
    assert error.value.status_code == 403

    monkeypatch.setattr(account, "settings", SimpleNamespace(admin_emails="admin@example.com"))
    monkeypatch.setattr(alerts, "get_settings", lambda: SimpleNamespace(
        brevo_api_key=SecretStr("api-key"), alert_from_email="sender@example.com",
    ))
    sent = []

    class Client:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, _url, **kwargs):
            sent.append(kwargs["json"])
            return httpx.Response(201, request=httpx.Request("POST", "https://api.brevo.com/v3/smtp/email"))

    monkeypatch.setattr(alerts.httpx, "Client", Client)
    response = alerts.send_test_email(request, "valid-token", session)

    assert response.status_code == 303
    assert sent[0]["sender"]["email"] == "sender@example.com"
    assert sent[0]["to"] == [{"email": "admin@example.com"}]
