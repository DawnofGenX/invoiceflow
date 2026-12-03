"""Tests for authentication, tokens, password hashing, demo seeding, and RBAC gating."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.security import create_token, hash_password, read_token, verify_password
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import User
from app.services.demo_users import ensure_demo_users

SAMPLES = Path(__file__).resolve().parent.parent / "demo-data" / "sample_invoices"


def _login_headers(client: TestClient, email: str, password: str | None = None) -> dict[str, str]:
    res = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": password if password is not None else settings.demo_password,
            "set_cookie": False,
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_password_hash_round_trip_and_corrupted_rejection():
    hashed = hash_password("correct-horse-battery-staple")
    assert hashed.startswith("pbkdf2_sha256$600000$")
    assert verify_password("correct-horse-battery-staple", hashed) is True
    assert verify_password("wrong-password", hashed) is False

    # Unique random salts
    assert hash_password("same") != hash_password("same")

    # Corrupted / unparseable / None hashes must return False without raising
    bad_hashes = [
        None,
        "",
        "not-a-hash",
        "bcrypt$12$abc$def",
        "pbkdf2_sha256$notanint$AAAA$BBBB",
        "pbkdf2_sha256$0$AAAA$BBBB",
        "pbkdf2_sha256$600000$!!!$BBBB",
        "pbkdf2_sha256$600000$AAAA$BBBB$extra",
        hashed[:-4] + "ZZZZ",
    ]
    for bad in bad_hashes:
        assert verify_password("correct-horse-battery-staple", bad) is False


def test_token_round_trip_tamper_and_expiry(monkeypatch):
    token, expires_at = create_token("user-123", "manager", hours=12)
    assert token.startswith("v1.")
    assert expires_at.tzinfo is not None

    payload = read_token(token)
    assert payload is not None
    assert payload["uid"] == "user-123"
    assert payload["role"] == "manager"
    assert isinstance(payload["exp"], int)
    assert payload["jti"]

    ver, body_b64, sig_b64 = token.split(".")
    # Tampered version / payload / signature / malformed
    assert read_token(f"v2.{body_b64}.{sig_b64}") is None
    flipped_body = ("A" if body_b64[0] != "A" else "B") + body_b64[1:]
    assert read_token(f"{ver}.{flipped_body}.{sig_b64}") is None
    flipped_sig = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
    assert read_token(f"{ver}.{body_b64}.{flipped_sig}") is None
    assert read_token("not-a-token") is None
    assert read_token("") is None

    # Expired token
    expired_token, _ = create_token("user-123", "manager", hours=-1)
    assert read_token(expired_token) is None

    # Secret key mismatch
    monkeypatch.setattr(settings, "secret_key", "a-completely-different-secret-key-1234")
    assert read_token(token) is None


def test_login_success_and_uniform_401_errors(anon_client):
    # Case-insensitive email match + cookie + body token match
    res = anon_client.post(
        "/api/auth/login",
        json={"email": "  MAYA.RAMAN@INVOICEFLOW.DEMO ", "password": settings.demo_password},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["user"]["email"] == "maya.raman@invoiceflow.demo"
    assert body["user"]["role"] == "manager"
    assert body["authority"] == {
        "level": 1,
        "role": "manager",
        "max_single_approval": 4999.99,
        "can_sign_dual": False,
        "can_upload": True,
        "can_administer": False,
    }
    assert body["token"].startswith("v1.")
    assert body["expires_at"]
    assert res.cookies.get("if_session") == body["token"]
    set_cookie = res.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "path=/" in set_cookie

    # Bad password
    bad_pw = anon_client.post(
        "/api/auth/login",
        json={"email": "maya.raman@invoiceflow.demo", "password": "wrong"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json() == {"detail": "Invalid email or password"}

    # Unknown email
    unknown = anon_client.post(
        "/api/auth/login",
        json={"email": "nobody@invoiceflow.demo", "password": settings.demo_password},
    )
    assert unknown.status_code == 401
    assert unknown.json() == {"detail": "Invalid email or password"}

    # User with null password_hash
    with SessionLocal() as db:
        db.add(User(email="unprovisioned@invoiceflow.demo", name="Unprovisioned", role="viewer", password_hash=None))
        db.commit()
    null_hash = anon_client.post(
        "/api/auth/login",
        json={"email": "unprovisioned@invoiceflow.demo", "password": settings.demo_password},
    )
    assert null_hash.status_code == 401
    assert null_hash.json() == {"detail": "Invalid email or password"}


def test_me_with_cookie_and_bearer_and_logout(anon_client):
    # Unauthenticated
    unauth = anon_client.get("/api/auth/me")
    assert unauth.status_code == 401
    assert unauth.json() == {"detail": "Not authenticated"}

    # Cookie auth
    login_cookie = anon_client.post(
        "/api/auth/login",
        json={"email": "auditor@invoiceflow.demo", "password": settings.demo_password},
    )
    assert login_cookie.status_code == 200
    me_cookie = anon_client.get("/api/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["user"]["role"] == "viewer"
    assert me_cookie.json()["authority"]["level"] == 0
    assert me_cookie.json()["authority"]["max_single_approval"] == 0.0

    # Logout clears cookie
    out = anon_client.post("/api/auth/logout")
    assert out.status_code == 204
    assert anon_client.get("/api/auth/me").status_code == 401

    # Bearer auth (without setting cookie)
    headers = _login_headers(anon_client, "priya.nair@invoiceflow.demo")
    me_bearer = anon_client.get("/api/auth/me", headers=headers)
    assert me_bearer.status_code == 200
    assert me_bearer.json()["user"]["email"] == "priya.nair@invoiceflow.demo"
    assert me_bearer.json()["authority"] == {
        "level": 2,
        "role": "admin",
        "max_single_approval": 9999.99,
        "can_sign_dual": True,
        "can_upload": True,
        "can_administer": True,
    }

    # Deleted user row -> 401
    with SessionLocal() as db:
        user = db.execute(select(User).where(User.email == "priya.nair@invoiceflow.demo")).scalar_one()
        db.delete(user)
        db.commit()
    assert anon_client.get("/api/auth/me", headers=headers).status_code == 401


def test_demo_users_enabled_and_disabled(anon_client, monkeypatch):
    res = anon_client.get("/api/auth/demo-users")
    assert res.status_code == 200
    users = res.json()
    assert len(users) == 4
    assert {u["email"] for u in users} == {
        "maya.raman@invoiceflow.demo",
        "daniel.okeefe@invoiceflow.demo",
        "priya.nair@invoiceflow.demo",
        "auditor@invoiceflow.demo",
    }
    assert all(u["password"] == settings.demo_password for u in users)

    monkeypatch.setattr(settings, "demo_users_enabled", False)
    disabled = anon_client.get("/api/auth/demo-users")
    assert disabled.status_code == 404


def test_ensure_demo_users_idempotent(anon_client):
    with SessionLocal() as db:
        assert ensure_demo_users(db) == 0
        count = len(db.execute(select(User)).scalars().all())
        assert count == 4


def test_production_startup_rejects_weak_secret(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    try:
        monkeypatch.setattr(settings, "production", True)
        for weak in ("change-me", "", "too-short-secret"):
            monkeypatch.setattr(settings, "secret_key", weak)
            with pytest.raises(RuntimeError):
                with TestClient(app):
                    pass

        monkeypatch.setattr(settings, "secret_key", "x" * 32)
        with TestClient(app) as c:
            assert c.get("/api/health").status_code == 200
    finally:
        Base.metadata.drop_all(engine)


def test_gating_matrix(anon_client):
    # Health stays public
    assert anon_client.get("/api/health").status_code == 200

    # Anonymous 401 across all protected endpoints
    for method, path in [
        ("GET", "/api/invoices/"),
        ("GET", "/api/invoices/inv-1"),
        ("GET", "/api/invoices/inv-1/audit"),
        ("GET", "/api/invoices/inv-1/audit/export"),
        ("GET", "/api/invoices/inv-1/stream"),
        ("POST", "/api/invoices/upload"),
        ("POST", "/api/invoices/upload-batch"),
        ("GET", "/api/dashboard/"),
        ("GET", "/api/audit/summary"),
        ("GET", "/api/vendors/"),
        ("GET", "/api/approvals/"),
        ("POST", "/api/approvals/req-1/decide"),
        ("POST", "/api/seed/"),
        ("POST", "/api/maintenance/reset-e2e"),
        ("GET", "/api/auth/me"),
    ]:
        res = anon_client.request(method, path)
        assert res.status_code == 401, f"{method} {path} -> {res.status_code}"
        assert res.json() == {"detail": "Not authenticated"}

    viewer = _login_headers(anon_client, "auditor@invoiceflow.demo")
    manager = _login_headers(anon_client, "maya.raman@invoiceflow.demo")
    admin = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")

    # Viewer can read
    for path in [
        "/api/invoices/",
        "/api/dashboard/",
        "/api/audit/summary",
        "/api/vendors/",
        "/api/approvals/",
    ]:
        assert anon_client.get(path, headers=viewer).status_code == 200, path

    # Viewer 403 on upload and seed/maintenance/decide
    pdf_bytes = (SAMPLES / "sample-clean.pdf").read_bytes()
    v_upload = anon_client.post(
        "/api/invoices/upload",
        files={"file": ("sample-clean.pdf", pdf_bytes, "application/pdf")},
        headers=viewer,
    )
    assert v_upload.status_code == 403
    assert "manager" in v_upload.json()["detail"].lower()

    v_batch = anon_client.post(
        "/api/invoices/upload-batch",
        files=[("files", ("sample-clean.pdf", pdf_bytes, "application/pdf"))],
        headers=viewer,
    )
    assert v_batch.status_code == 403

    v_decide = anon_client.post(
        "/api/approvals/req-1/decide",
        json={"decision": "approve"},
        headers=viewer,
    )
    assert v_decide.status_code == 403

    v_seed = anon_client.post("/api/seed/", headers=viewer)
    assert v_seed.status_code == 403
    assert "admin" in v_seed.json()["detail"].lower()

    # Manager 403 on seed/maintenance, 201 on upload
    m_seed = anon_client.post("/api/seed/", headers=manager)
    assert m_seed.status_code == 403
    assert "admin" in m_seed.json()["detail"].lower()

    m_maint = anon_client.post("/api/maintenance/reset-e2e", headers=manager)
    assert m_maint.status_code == 403

    m_upload = anon_client.post(
        "/api/invoices/upload",
        files={"file": ("sample-clean.pdf", pdf_bytes, "application/pdf")},
        headers=manager,
    )
    assert m_upload.status_code == 201, m_upload.text

    # Admin 200 on seed
    a_seed = anon_client.post("/api/seed/", headers=admin)
    assert a_seed.status_code == 200, a_seed.text
