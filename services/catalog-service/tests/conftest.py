import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update({"ENVIRONMENT": "test", "DATABASE_URL": "sqlite://", "SEED_ON_STARTUP": "true"})

import pytest
from fastapi.testclient import TestClient

from app.db import Base, engine
from app.main import app
from insurehub_common.auth import create_access_token


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c


def auth(role: str = "customer") -> dict[str, str]:
    token = create_access_token(user_id=f"{role}-1", email=f"{role}@example.com", role=role)
    return {"Authorization": f"Bearer {token}"}
