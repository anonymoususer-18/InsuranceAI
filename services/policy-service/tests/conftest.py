import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update({"ENVIRONMENT": "test", "DATABASE_URL": "sqlite://"})

import pytest
from fastapi.testclient import TestClient

from app.clients import QuoteNotFoundError, get_quote_client
from app.db import Base, engine
from app.main import app
from insurehub_common.auth import create_access_token

INTERNAL = {"X-Internal-Token": os.environ["INTERNAL_SERVICE_TOKEN"]}


def make_quote(quote_id="q-1", category="health", expired=False):
    return {
        "id": quote_id,
        "category": category,
        "expired": expired,
        "offers": [
            {
                "id": "offer-1",
                "plan_id": "plan-1",
                "plan_name": "Family Shield Plus",
                "insurer": {"name": "Aegis Shield General"},
                "cover_amount": 1_000_000,
                "base_premium": 10_000.0,
                "gst": 1_800.0,
                "total_premium": 11_800.0,
                "coverage_days": 365,
            }
        ],
    }


class FakeQuotes:
    def __init__(self) -> None:
        self.quotes = {"q-1": make_quote(), "q-life": make_quote("q-life", "life")}
        self.tokens: list[str] = []

    def get_quote(self, quote_id, user_token):
        self.tokens.append(user_token)
        if quote_id not in self.quotes:
            raise QuoteNotFoundError(quote_id)
        return self.quotes[quote_id]


@pytest.fixture
def quotes():
    return FakeQuotes()


@pytest.fixture
def client(quotes):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_quote_client] = lambda: quotes
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth(user_id="alice", role="customer"):
    token = create_access_token(user_id=user_id, email=f"{user_id}@example.com", role=role)
    return {"Authorization": f"Bearer {token}"}


INSURED = {
    "full_name": "Asha Rao",
    "date_of_birth": "1992-04-10",
    "email": "asha@example.com",
    "phone": "9876543210",
}


def buy(client, user="alice", quote_id="q-1", offer_id="offer-1", insured=None):
    return client.post(
        "/api/policies",
        json={"quote_id": quote_id, "offer_id": offer_id, "insured": insured or INSURED},
        headers=auth(user),
    )
