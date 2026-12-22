"""Test setup. Requires a PostgreSQL database dedicated to tests (its tables are DROPPED and recreated):

    TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/arzadzz_test pytest backend/tests
"""
import os

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.skip("Set TEST_DATABASE_URL to run the API tests", allow_module_level=True)

os.environ.update(DATABASE_URL=TEST_URL, JWT_SECRET_KEY="pytest-secret-key-0123456789abcdef-0123456789",
                  ADMIN_EMAIL="admin@example.com", ADMIN_PASSWORD="AdminPass#2026", EXPOSE_RESET_TOKEN="true",
                  APP_ENV="development", MAX_FAILED_LOGINS="3")

from fastapi.testclient import TestClient  # noqa: E402

from backend.database import Base, engine  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as c:  # runs lifespan: creates tables, roles and the bootstrap admin
        yield c
    Base.metadata.drop_all(bind=engine)


def _login(client, email, password, remember=False):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password, "remember_me": remember})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def admin_h(client):
    return {"Authorization": f"Bearer {_login(client, 'admin@example.com', 'AdminPass#2026')}"}


@pytest.fixture(scope="session")
def customer(client):
    email, pw = "jane@example.com", "JanePass#2026"
    r = client.post("/api/v1/auth/register", json={"email": email, "full_name": "Jane Doe", "password": pw})
    assert r.status_code == 201, r.text
    return {"email": email, "password": pw, "headers": {"Authorization": f"Bearer {_login(client, email, pw)}"}}
