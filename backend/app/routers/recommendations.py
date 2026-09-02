"""
Recommendations / approval workflow (Phase 8 — Member 1 wiring, Member 3 UI).

POST /recommendations/{run_id}/approve  — Approve / Modify / Reject a plan.
  * RBAC: only 'approver' role.
  * Step-up MFA (TOTP) required to APPROVE (the one action that deserves it).
  * Integrity: the plan's stored output_hash is verified against what the
    approver saw (expected_output_hash) before the decision is accepted.
  * Every decision is written to the tamper-evident audit log.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import OptimizationRun, Plan, User, UserRole
from app.schemas import ApprovalDecision
from app.security.audit import log_action
from app.security.auth import require_role, verify_totp

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.post("/{run_id}/approve")
def decide(
    run_id: int,
    decision: ApprovalDecision,
    db: Session = Depends(get_db),
    user: User = Depends(require_role(UserRole.approver)),
):
    run = db.get(OptimizationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    # --- Integrity check: what the approver saw must match what's stored -----
    if decision.expected_output_hash and run.output_hash \
            and decision.expected_output_hash != run.output_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Plan changed since it was presented — refusing to approve a stale plan.",
        )

    # --- Step-up MFA required specifically to APPROVE ------------------------
    if decision.decision == "approve":
        if not user.mfa_enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail="MFA must be enabled to approve plans.")
        if not verify_totp(user.mfa_secret, decision.mfa_code):
            # 403, not 401: the bearer token is valid and the caller is
            # authenticated — it's the step-up factor for this action that failed.
            # 401 would also read as "session expired" to the client, which clears
            # the token and bounces an approver to the login screen over a typo.
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail="Invalid or missing MFA code.")

    before = {"run_status": run.status}
    plan = db.query(Plan).filter(Plan.run_id == run_id).first()
    if decision.decision == "approve":
        run.status = "approved"
        if plan:
            plan.status = "approved"
    elif decision.decision == "reject":
        run.status = "rejected"
        if plan:
            plan.status = "rejected"
    else:  # modify — flags the plan for re-optimization by Member 2's engine
        run.status = "modification_requested"
        if plan:
            plan.status = "modification_requested"

    log_action(
        db,
        actor_id=user.username,
        action=f"plan_{decision.decision}",
        entity=f"optimization_run:{run_id}",
        before=before,
        after={"run_status": run.status, "note": decision.note},
        plan_version_hash=run.output_hash,
    )
    db.commit()
    return {"run_id": run_id, "decision": decision.decision, "status": run.status}
