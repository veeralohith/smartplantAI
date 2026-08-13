"""Test configuration: isolated temp database + fast demo data."""
import os
import tempfile

# Must be set before any backend import.
_tmp = tempfile.mkdtemp(prefix="wattwise_test_")
os.environ["WATTWISE_DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["DEMO_DAYS"] = "45"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.database.engine import SessionLocal, init_db  # noqa: E402
from backend.database.models import Facility, User  # noqa: E402
from backend.services.demo_loader import create_demo_facility  # noqa: E402
from backend.utils.security import hash_password  # noqa: E402


@pytest.fixture(scope="session")
def db():
    init_db()
    session = SessionLocal()
    if not session.query(User).filter_by(email="admin@wattwise.ai").first():
        session.add(User(email="admin@wattwise.ai", name="Test Admin",
                         password_hash=hash_password("admin123"), role="admin"))
        session.commit()
    yield session
    session.close()


@pytest.fixture(scope="session")
def facility(db):
    facility = create_demo_facility(db, force=True)
    # Run the full analysis pipeline so anomalies/recommendations/forecasts exist.
    from backend.agents.orchestrator import run_pipeline
    run_pipeline(db, facility.id, persist=True)
    return facility


@pytest.fixture(scope="session")
def client():
    from backend.main import app
    # Context manager triggers lifespan -> init_db() creates all tables.
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def token(client, db):
    res = client.post("/api/auth/login", json={"email": "admin@wattwise.ai", "password": "admin123"})
    assert res.status_code == 200
    return res.json()["token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}
