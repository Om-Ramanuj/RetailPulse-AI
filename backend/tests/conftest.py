from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Configure temp paths before importing app settings
_TMPDIR = tempfile.mkdtemp(prefix="retailpulse_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMPDIR) / 'test.db'}"
os.environ["UPLOAD_DIR"] = str(Path(_TMPDIR) / "uploads")
os.environ["BACKUP_DIR"] = str(Path(_TMPDIR) / "backups")
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-only-must-be-long-enough-123456"

from app.core.database import Base, get_db  # noqa: E402
from app.core.deps import seed_roles_and_settings  # noqa: E402
from app.main import app  # noqa: E402

test_engine = create_engine(
    os.environ["DATABASE_URL"],
    connect_args={"check_same_thread": False},
    future=True,
)


@event.listens_for(test_engine, "connect")
def _fk_on(dbapi_connection, _record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, future=True)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    db = TestingSessionLocal()
    try:
        seed_roles_and_settings(db)
    finally:
        db.close()
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def auth_tokens(client: TestClient):
    # Bootstrap OWNER
    r = client.post(
        "/api/v1/auth/bootstrap",
        json={
            "email": "owner@example.com",
            "full_name": "Test Owner",
            "password": "OwnerPassword123!",
        },
    )
    assert r.status_code == 201, r.text
    owner_token = r.json()["access_token"]
    owner_hdr = {"Authorization": f"Bearer {owner_token}"}

    # Create MANAGER
    r = client.post(
        "/api/v1/auth/users",
        headers=owner_hdr,
        json={
            "email": "manager@example.com",
            "full_name": "Test Manager",
            "password": "ManagerPassword123!",
            "role": "MANAGER",
        },
    )
    assert r.status_code == 201, r.text
    mgr_login = client.post(
        "/api/v1/auth/login",
        json={"email": "manager@example.com", "password": "ManagerPassword123!"},
    )
    assert mgr_login.status_code == 200
    mgr_hdr = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

    # Create FINANCE
    r = client.post(
        "/api/v1/auth/users",
        headers=owner_hdr,
        json={
            "email": "finance@example.com",
            "full_name": "Test Finance",
            "password": "FinancePassword123!",
            "role": "FINANCE",
        },
    )
    assert r.status_code == 201, r.text
    fin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "finance@example.com", "password": "FinancePassword123!"},
    )
    assert fin_login.status_code == 200
    fin_hdr = {"Authorization": f"Bearer {fin_login.json()['access_token']}"}

    return {"owner": owner_hdr, "manager": mgr_hdr, "finance": fin_hdr}
