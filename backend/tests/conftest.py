"""Test bootstrap: force the offline LLM stub, isolated DB, and shared clients.

This module is imported by pytest before any test module, so the environment is set
before `app.config` is loaded and caches its settings.
"""
import os
from pathlib import Path

os.environ.setdefault("LLM_STUB", "1")
os.environ.setdefault(
    "DATABASE_URL",
    f"sqlite:///{(Path(__file__).resolve().parent / 'test_invoiceflow.db').as_posix()}",
)

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import Base, engine
from app.main import app


@pytest.fixture(autouse=True)
def _isolate_upload_dir(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))


@pytest.fixture()
def anon_client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(engine)


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        login = c.post(
            "/api/auth/login",
            json={
                "email": "daniel.okeefe@invoiceflow.demo",
                "password": settings.demo_password,
            },
        )
        assert login.status_code == 200, login.text
        c.headers["Authorization"] = f"Bearer {login.json()['token']}"
        seed = c.post("/api/seed/")
        assert seed.status_code == 200, seed.text
        yield c
    Base.metadata.drop_all(engine)
