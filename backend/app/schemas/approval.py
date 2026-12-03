"""Pydantic schemas for approval requests."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ApprovalActorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    role: str


class ApprovalSignatureOut(BaseModel):
    user_id: str
    name: str
    role: str
    decision: str
    comment: str | None = None
    at: datetime


class ApprovalInvoiceOut(BaseModel):
    invoice_number: str
    vendor_name: str
    amount: float
    status: str


class ApprovalRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    invoice_id: str
    approver_id: str | None = None
    status: str
    amount_threshold: float | None = None
    reason: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None
    required_role: str
    required_signatures: int
    signed_count: int
    approver: ApprovalActorOut | None = None
    signatures: list[ApprovalSignatureOut] = []
    can_current_user_decide: bool
    blocked_reason: str | None = None
    invoice: ApprovalInvoiceOut | None = None


class ApprovalDecisionIn(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")
    comment: str | None = None


class ApprovalDecisionOut(BaseModel):
    approval_status: str
    invoice_status: str
    signed: int
    required: int
    message: str
