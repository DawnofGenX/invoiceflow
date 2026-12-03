"""Portfolio export endpoints: full invoice register + decision trails."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.deps import require_level
from app.database import get_db
from app.models import InvoiceStatus
from app.services.portfolio_export import collect, to_json, to_pdf

router = APIRouter()

_ALLOWED_STATUSES = [s.value for s in InvoiceStatus]


@router.get("/register", dependencies=[Depends(require_level(0))])
@router.get("/register/", dependencies=[Depends(require_level(0))])
def export_register(
    format: str = "json",
    status: str | None = None,
    vendor: str | None = None,
    db: Session = Depends(get_db),
) -> Response:
    """Export the filtered invoice register and audit trails as JSON or PDF."""
    fmt = format.lower().strip()
    if fmt not in ("json", "pdf"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported export format: expected json or pdf",
        )

    status_clean = status.strip() if status is not None else None
    if status_clean == "":
        status_clean = None
    if status_clean is not None and status_clean not in _ALLOWED_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported status '{status_clean}': expected one of {', '.join(_ALLOWED_STATUSES)}",
        )

    vendor_clean = vendor.strip() if vendor is not None else None
    if vendor_clean == "":
        vendor_clean = None

    payload = collect(db, status=status_clean, vendor=vendor_clean)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    filename = f"invoiceflow-register-{stamp}.{fmt}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}

    if fmt == "pdf":
        return Response(
            content=to_pdf(payload),
            media_type="application/pdf",
            headers=headers,
        )

    return Response(
        content=to_json(payload),
        media_type="application/json",
        headers=headers,
    )
