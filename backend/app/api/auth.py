"""Authentication endpoints: login, logout, current session, demo users."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import authority_for, get_current_user
from app.auth.security import create_token, verify_password
from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import (
    AuthorityOut,
    DemoUserOut,
    LoginRequest,
    LoginResponse,
    MeResponse,
    UserOut,
)
from app.services.demo_users import DEMO_ACCOUNTS

router = APIRouter()


@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    """Authenticate by email/password, issue a v1 session token, and set `if_session`."""
    email_norm = body.email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == email_norm)
    ).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token, expires_at = create_token(user.id, user.role, settings.session_hours)
    if body.set_cookie:
        response.set_cookie(
            key="if_session",
            value=token,
            httponly=True,
            path="/",
            max_age=settings.session_hours * 3600,
            samesite=settings.cookie_samesite,
            secure=settings.cookie_secure,
        )

    return LoginResponse(
        user=UserOut.model_validate(user),
        authority=AuthorityOut(**authority_for(user)),
        token=token,
        expires_at=expires_at,
    )


@router.post("/logout", status_code=204)
def logout() -> Response:
    """Clear the `if_session` cookie (stateless token; client discards bearer token)."""
    response = Response(status_code=204)
    response.delete_cookie(
        key="if_session",
        path="/",
        httponly=True,
        samesite=settings.cookie_samesite,
        secure=settings.cookie_secure,
    )
    return response


@router.get("/me", response_model=MeResponse)
def me(user: User = Depends(get_current_user)) -> MeResponse:
    """Return the authenticated user and computed authority."""
    return MeResponse(
        user=UserOut.model_validate(user),
        authority=AuthorityOut(**authority_for(user)),
    )


@router.get("/demo-users", response_model=list[DemoUserOut])
def demo_users() -> list[DemoUserOut]:
    """Return the demo accounts and password when `demo_users_enabled` is true."""
    if not settings.demo_users_enabled:
        raise HTTPException(status_code=404, detail="Demo users are disabled")
    return [
        DemoUserOut(
            email=email,
            name=name,
            role=role,
            password=settings.demo_password,
        )
        for email, name, role in DEMO_ACCOUNTS
    ]
