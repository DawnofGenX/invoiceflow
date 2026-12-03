"""Dashboard aggregate stats."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import require_level
from app.database import get_db
from app.models import ApprovalRequest, ApprovalStatus, Invoice, InvoiceStatus
from app.schemas import DashboardStats
from app.services.metrics import automation_counts

router = APIRouter()


# Alias without the trailing slash: dev reverse proxies normalise it away.
@router.get(
    "",
    response_model=DashboardStats,
    dependencies=[Depends(require_level(0))],
)
@router.get(
    "/",
    response_model=DashboardStats,
    dependencies=[Depends(require_level(0))],
)
def dashboard(db: Session = Depends(get_db)) -> DashboardStats:
    statuses = list(db.execute(select(Invoice.status)).scalars())
    by_status: dict[str, int] = {}
    for s in statuses:
        by_status[s] = by_status.get(s, 0) + 1

    total_amount = db.execute(
        select(func.coalesce(func.sum(Invoice.amount), 0))
    ).scalar_one()
    pending = db.execute(
        select(func.count())
        .select_from(ApprovalRequest)
        .where(ApprovalRequest.status == ApprovalStatus.PENDING.value)
    ).scalar_one()
    counts = automation_counts(db)

    return DashboardStats(
        total_invoices=counts["total_invoices"],
        by_status=by_status,
        total_amount=float(total_amount or 0),
        pending_approvals=int(pending),
        needs_review=by_status.get(InvoiceStatus.NEEDS_REVIEW.value, 0),
        auto_approved=counts["automated"],
        human_signed=counts["human_signed"],
        automation_rate=counts["automation_rate"],
        automation_definition=counts["definition"],
    )
