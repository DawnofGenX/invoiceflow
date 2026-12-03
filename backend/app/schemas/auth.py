"""Pydantic schemas for authentication, session authority, and demo users."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LoginRequest(BaseModel):
    email: str
    password: str
    set_cookie: bool = True


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str
    role: str


class AuthorityOut(BaseModel):
    level: int
    role: str
    max_single_approval: float
    can_sign_dual: bool
    can_upload: bool
    can_administer: bool


class MeResponse(BaseModel):
    user: UserOut
    authority: AuthorityOut


class LoginResponse(MeResponse):
    token: str
    expires_at: datetime


class DemoUserOut(BaseModel):
    email: str
    name: str
    role: str
    password: str
