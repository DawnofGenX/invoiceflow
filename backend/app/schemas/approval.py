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


class ExceptionResolveIn(BaseModel):
    decision: str = Field(..., pattern="^(waive|reject)$")
    reason: str | None = None


class ExceptionResolveOut(BaseModel):
    invoice_id: str
    decision: str
    invoice_status: str
    approval_request_id: str | None = None
    required_role: str | None = None
    signed_count: int | None = None
    required_signatures: int | None = None
    message: str


class ExceptionItemOut(BaseModel):
    invoice_id: str
    invoice_number: str
    vendor_name: str
    amount: float
    currency: str
    po_number: str | None = None
    created_at: datetime
    failed_rules: list[str] = []
    requires_admin_to_waive: bool
    spend_role_after_waive: str
    triage_summary: str | None = None
    triage_recommended_action: str | None = None
    can_current_user_waive: bool
    can_current_user_reject: bool
    blocked_reason: str | None = None
