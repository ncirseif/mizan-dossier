"""Shared test fixtures. Owner: A. Tests use a throwaway data dir and database (never the demo DB)."""
from __future__ import annotations

import os
import re
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="mizan-test-")
os.environ["MIZAN_DATA_DIR"] = _tmp
os.environ["MIZAN_SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["ANTHROPIC_API_KEY"] = ""  # tests never call a real model
os.environ["MIZAN_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"  # unreachable on purpose
os.environ["MIZAN_LOCAL_OCR"] = "0"  # older tests cover the manual photo path; tests/agent/test_agent_ocr.py turns it on

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app.core import db as dbmod  # noqa: E402
from app.core.db import Base, SessionLocal, init_db  # noqa: E402
from app.core.models import Client, Role, User  # noqa: E402
from app.core.security import hash_password  # noqa: E402

PASSWORD = "test-password-123"


@pytest.fixture()
def db():
    init_db()
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def clean_db():
    init_db()
    yield
    with dbmod.engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(delete(table))


@pytest.fixture()
def seeded(db):
    a = Client(name="Client A Démo")
    b = Client(name="Client B Démo")
    db.add_all([a, b])
    db.flush()
    users = {
        "sami": User(username="sami", display_name="Sami", role=Role.CLIENT, client_id=a.id, password_hash=hash_password(PASSWORD)),
        "leila": User(username="leila", display_name="Leila", role=Role.CLIENT, client_id=b.id, password_hash=hash_password(PASSWORD)),
        "expert": User(username="expert", display_name="Expert", role=Role.ACCOUNTANT, password_hash=hash_password(PASSWORD)),
    }
    db.add_all(users.values())
    db.commit()
    return {"clients": {"a": a, "b": b}, "users": users}


def login(client: TestClient, username: str) -> str:
    """Log in through the real form (with CSRF). Returns the session CSRF token."""
    page = client.get("/login")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    r = client.post("/login", data={"username": username, "password": PASSWORD, "csrf_token": token},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/", r.text
    return client.get("/api/me").json()["csrf_token"]


@pytest.fixture()
def make_client():
    from app.main import app

    def _make() -> TestClient:
        return TestClient(app)
    return _make
