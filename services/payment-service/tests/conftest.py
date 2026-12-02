import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update({"ENVIRONMENT": "test", "DATABASE_URL": "sqlite://"})

import pytest
from fastapi.testclient import TestClient

from app.clients import PolicyNotFoundError, get_policy_client
from app.db import Base, engine
from app.main import app
from insurehub_common.auth import create_access_token
from insurehub_common.http import UpstreamError


class FakePolicies:
    def __init__(self) -> None:
        self.policies = {
            "pol-1": {
                "id": "pol-1",
                "policy_number": "IH-HLT-2026-ABCD1234",
                "owner_id": "alice",
                "status": "PENDING_PAYMENT",
                "premium": 11_800.0,
            }
        }
        self.activations: list[tuple[str, str]] = []
        self.activation_down = False

    def get_policy(self, policy_id, user_token):
        if policy_id not in self.policies:
            raise PolicyNotFoundError(policy_id)
        return self.policies[policy_id]

    def activate(self, policy_id, payment_id):
        if self.activation_down:
            raise UpstreamError("policy-service", "unavailable")
        self.activations.append((policy_id, payment_id))
        self.policies[policy_id]["status"] = "ACTIVE"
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


def start_payment(client, user="alice", policy_id="pol-1"):
    return client.post("/api/payments", json={"policy_id": policy_id}, headers=auth(user))


def confirm(client, payment_id, token="tok_visa_success", method="card", user="alice"):
    return client.post(
        f"/api/payments/{payment_id}/confirm",
        json={"method": method, "instrument_token": token},
        headers=auth(user),
    )
