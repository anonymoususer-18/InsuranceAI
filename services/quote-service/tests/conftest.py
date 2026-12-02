import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update({"ENVIRONMENT": "test", "DATABASE_URL": "sqlite://"})

import pytest
from fastapi.testclient import TestClient

from app.clients import get_catalog_client
from app.db import Base, engine
from app.main import app
from insurehub_common.auth import create_access_token

INSURER = {
    "id": "ins-1",
    "name": "Test Insurer",
    "rating": 4.5,
    "claim_settlement_ratio": 98.0,
    "brand_color": "#123456",
}


def make_plan(plan_id: str, category: str, **overrides):
    defaults = {
        "health": {"base_rate": 600, "min_cover": 300_000, "max_cover": 10_000_000},
        "life": {"base_rate": 120, "min_cover": 2_500_000, "max_cover": 50_000_000},
        "motor": {"base_rate": 2.4, "min_cover": 100_000, "max_cover": 5_000_000},
        "travel": {"base_rate": 90, "min_cover": 2_500_000, "max_cover": 20_000_000},
    }[category]
    return {
        "id": plan_id,
        "name": f"Plan {plan_id}",
        "category": category,
        "min_entry_age": 1 if category == "travel" else 18,
        "max_entry_age": 65,
        "waiting_period_months": 0,
        "network_hospitals": None,
        "features": ["f1"],
        "is_active": True,
        "insurer": INSURER,
        **defaults,
        **overrides,
    }


class FakeCatalog:
    def __init__(self) -> None:
        self.plans = [
            make_plan("h-cheap", "health", base_rate=450),
            make_plan("h-pricey", "health", base_rate=700),
            make_plan("h-senior", "health", min_entry_age=55, max_entry_age=80),
            make_plan("l-1", "life"),
            make_plan("m-1", "motor"),
            make_plan("t-1", "travel"),
        ]
        self.calls = 0

    def active_plans(self, category: str):
        self.calls += 1
        return [p for p in self.plans if p["category"] == category]


@pytest.fixture
def catalog():
    return FakeCatalog()


@pytest.fixture
def client(catalog):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_catalog_client] = lambda: catalog
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth(user_id: str = "user-1", role: str = "customer") -> dict[str, str]:
    token = create_access_token(user_id=user_id, email=f"{user_id}@example.com", role=role)
    return {"Authorization": f"Bearer {token}"}


HEALTH_REQUEST = {
    "category": "health",
    "details": {"member_ages": [34, 31, 4], "sum_insured": 1_000_000, "city_tier": 1},
}
