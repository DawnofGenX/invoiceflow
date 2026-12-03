"""InvoiceFlow FastAPI application."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import approvals, audit, auth, controls, dashboard, exports, invoices, maintenance, seed, vendors
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.services.demo_users import ensure_demo_users


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.production and (
        settings.secret_key in {"change-me", ""} or len(settings.secret_key) < 32
    ):
        raise RuntimeError(
            "Refusing to start in production with a default or short SECRET_KEY"
        )
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        ensure_demo_users(db)
    finally:
        db.close()
    yield


app = FastAPI(title="InvoiceFlow", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(invoices.router, prefix="/api/invoices", tags=["invoices"])
app.include_router(approvals.router, prefix="/api/approvals", tags=["approvals"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["dashboard"])
app.include_router(seed.router, prefix="/api/seed", tags=["seed"])
app.include_router(audit.router, prefix="/api/audit", tags=["audit"])
app.include_router(vendors.router, prefix="/api/vendors", tags=["vendors"])
app.include_router(maintenance.router, prefix="/api/maintenance", tags=["maintenance"])
app.include_router(exports.router, prefix="/api/exports", tags=["exports"])
app.include_router(controls.po_router, prefix="/api/purchase-orders", tags=["purchase-orders"])
app.include_router(controls.rules_router, prefix="/api/controls", tags=["controls"])


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "invoiceflow"}
