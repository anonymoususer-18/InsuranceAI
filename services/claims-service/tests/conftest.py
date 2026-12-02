import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update({"ENVIRONMENT": "test", "DATABASE_URL": "sqlite://"})

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.clients import PolicyNotFoundError, get_policy_client
from app.db import Base, engine
from app.main import app
from insurehub_common.auth import create_access_token
from insurehub_common.utils import utcnow


def make_policy(
    policy_id="pol-1", category="health", status="ACTIVE", owner="alice", cover=500_000
):
    start = utcnow() - timedelta(days=30)
    return {
        "id": policy_id,
        "policy_number": f"IH-TST-{policy_id}",
        "owner_id": owner,
        "status": status,
        "category": category,
        "cover_amount": cover,
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=365)).isoformat(),
    }


class FakePolicies:
    def __init__(self) -> None:
        self.policies = {
            "pol-1": make_policy(),
            "pol-life": make_policy("pol-life", "life", cover=10_000_000),
            "pol-pending": make_policy("pol-pending", status="PENDING_PAYMENT"),
        }

    def get_policy(self, policy_id, user_token):
        if policy_id not in self.policies:
            raise PolicyNotFoundError(policy_id)
        return self.policies[policy_id]


@pytest.fixture
def policies():
    return FakePolicies()


@pytest.fixture
def client(policies):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_policy_client] = lambda: policies
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth(user_id="alice", role="customer"):
    token = create_access_token(user_id=user_id, email=f"{user_id}@example.com", role=role)
    return {"Authorization": f"Bearer {token}"}


ADMIN = auth("root", "admin")


def file_claim(client, user="alice", **overrides):
    body = {
        "policy_id": "pol-1",
        "claim_type": "hospitalisation",
        "incident_date": (date.today() - timedelta(days=2)).isoformat(),
        "amount": 120_000,
        "description": "Admitted for dengue treatment for 4 days",
        **overrides,
    }
    return client.post("/api/claims", json=body, headers=auth(user))


def move(client, claim_id, status, **kw):
    return client.post(
        f"/api/claims/{claim_id}/transition", json={"status": status, **kw}, headers=ADMIN
    )
