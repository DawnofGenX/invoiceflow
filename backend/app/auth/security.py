"""Password hashing and HMAC-SHA256 stateless session tokens (stdlib only)."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone

from app.config import settings

PBKDF2_ITERATIONS = 600_000
SALT_BYTES = 16


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    raw = text.encode("ascii")
    pad = (-len(raw)) % 4
    return base64.urlsafe_b64decode(raw + (b"=" * pad))


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = secrets.token_bytes(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(dk).decode('ascii')}"
    )


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time verification against a stored pbkdf2_sha256 hash; unparseable -> False."""
    if not stored or not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 4:
        return False
    algo, iters_str, salt_b64, hash_b64 = parts
    if algo != "pbkdf2_sha256":
        return False
    try:
        iters = int(iters_str)
        if iters <= 0:
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
        expected = base64.b64decode(hash_b64.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError, binascii.Error):
        return False
    if not salt or not expected:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(dk, expected)


def create_token(user_id: str, role: str, hours: int) -> tuple[str, datetime]:
    """Create a signed v1 session token and its UTC expiration timestamp."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=hours)
    payload = {
        "uid": user_id,
        "role": role,
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_urlsafe(16),
    }
    payload_bytes = json.dumps(
        payload, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    sig = hmac.new(
        settings.secret_key.encode("utf-8"), payload_bytes, hashlib.sha256
    ).digest()
    token = f"v1.{_b64url_encode(payload_bytes)}.{_b64url_encode(sig)}"
    return token, expires_at


def read_token(token: str) -> dict | None:
    """Verify signature and expiry on a v1 session token; return payload dict or None."""
    if not token or not isinstance(token, str):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    version, payload_b64, sig_b64 = parts
    if version != "v1" or not payload_b64 or not sig_b64:
        return None
    try:
        payload_bytes = _b64url_decode(payload_b64)
        sig_bytes = _b64url_decode(sig_b64)
    except (ValueError, UnicodeEncodeError, binascii.Error):
        return None
    if _b64url_encode(payload_bytes) != payload_b64 or _b64url_encode(sig_bytes) != sig_b64:
        return None

    expected_sig = hmac.new(
        settings.secret_key.encode("utf-8"), payload_bytes, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(sig_bytes, expected_sig):
        return None

    try:
        data = json.loads(payload_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    exp = data.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return None
    if exp <= time.time():
        return None
    if not data.get("uid") or not data.get("role") or not data.get("jti"):
        return None
    return data
