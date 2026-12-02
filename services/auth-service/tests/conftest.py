import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": "sqlite://",
        "PASSWORD_HASH_ITERATIONS": "1000",
        "ADMIN_EMAIL": "admin@example.com",
        "ADMIN_PASSWORD": "Admin@12345",
    }
)

import pytest
from fastapi.testclient import TestClient

from app.db import Base, engine
from app.main import app


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c


VALID_USER = {
    "email": "Asha@Example.com",
    "password": "Str0ng!Pass",
    "full_name": "  Asha   Rao ",
    "phone": "9876543210",
}
