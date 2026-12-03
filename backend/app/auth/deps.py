"""FastAPI authentication and role-authority dependencies."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.security import read_token
from app.database import get_db
from app.models import User

_AUTHORITY_BY_ROLE: dict[str, dict] = {
    "viewer": {
        "level": 0,
        "role": "viewer",
        "max_single_approval": 0.0,
        "can_sign_dual": False,
        "can_upload": False,
        "can_administer": False,
    },
    "manager": {
        "level": 1,
        "role": "manager",
        "max_single_approval": 4999.99,
        "can_sign_dual": False,
        "can_upload": True,
        "can_administer": False,
    },
    "admin": {
        "level": 2,
        "role": "admin",
        "max_single_approval": 9999.99,
        "can_sign_dual": True,
        "can_upload": True,
        "can_administer": True,
    },
}

_LEVEL_NAMES: dict[int, str] = {
    0: "viewer",
    1: "manager",
    2: "admin",
}


def _extract_bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth:
        return None
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def authority_for(user: User) -> dict:
    """Return the authority matrix dictionary for the given user."""
    template = _AUTHORITY_BY_ROLE.get(user.role)
    if template is None:
        return {**_AUTHORITY_BY_ROLE["viewer"], "role": user.role}
    return dict(template)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Authenticate via `if_session` cookie or `Authorization: Bearer` header."""
    token = request.cookies.get("if_session") or _extract_bearer(request)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = read_token(token)
    if payload is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = db.get(User, payload["uid"])
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


def require_level(min_level: int):
    """Return a FastAPI dependency requiring at least `min_level` authority."""
    required_role = _LEVEL_NAMES.get(min_level, f"level {min_level}")

    def _require(user: User = Depends(get_current_user)) -> User:
        if authority_for(user)["level"] < min_level:
            raise HTTPException(
                status_code=403,
                detail=f"This action requires {required_role} authority or higher",
            )
        return user

    return _require
