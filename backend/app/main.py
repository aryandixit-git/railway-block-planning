"""
FastAPI application entrypoint — Unified Block Planning System (SIH26027).
Member 1 (Backend & Data Lead).

Wires: CORS allow-list, rate limiting, all routers, health + audit-verify.
Run locally:  uvicorn app.main:app --reload
"""
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.limiter import limiter
from app.routers import (
    auth,
    catalog,
    maintenance,
    optimization,
    recommendations,
    simulation,
)
from app.security.audit import verify_chain
from app.security.auth import require_role
from app.models import UserRole

app = FastAPI(
    title="Unified Block Planning System — API",
    version="0.1.0",
    description="SIH26027 · Ministry of Railways. Decision-support only — "
                "never controls signalling/interlocking/routing.",
)

# Rate limiting (compute-heavy endpoints protected in their routers).
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS — explicit allow-list, never a wildcard (Master Plan §11).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(maintenance.router)
app.include_router(optimization.router)
app.include_router(simulation.router)
app.include_router(recommendations.router)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "env": settings.APP_ENV}


@app.get("/audit/verify", tags=["ops"])
def audit_verify(
    db: Session = Depends(get_db),
    _=Depends(require_role(UserRole.auditor, UserRole.approver)),
):
    """Recompute the audit hash chain — False means the log was tampered with."""
    return {"intact": verify_chain(db)}
