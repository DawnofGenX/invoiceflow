"""Idempotent seeding of the four demo accounts."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.config import settings
from app.models import User

DEMO_ACCOUNTS: tuple[tuple[str, str, str], ...] = (
    ("maya.raman@invoiceflow.demo", "Maya Raman", "manager"),
    ("daniel.okeefe@invoiceflow.demo", "Daniel O'Keefe", "admin"),
    ("priya.nair@invoiceflow.demo", "Priya Nair", "admin"),
    ("auditor@invoiceflow.demo", "Ada Whitfield", "viewer"),
)


def ensure_demo_users(db: Session) -> int:
    """Seed the four demo users when enabled and the users table is empty."""
    if not settings.demo_users_enabled:
        return 0
    if db.execute(select(User.id).limit(1)).first() is not None:
        return 0
    for email, name, role in DEMO_ACCOUNTS:
        db.add(
            User(
                email=email,
                name=name,
                role=role,
                password_hash=hash_password(settings.demo_password),
            )
        )
    db.commit()
    return len(DEMO_ACCOUNTS)
