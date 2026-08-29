"""
OR-Tools scheduling engine — Member 2 (AI/ML & Optimization) owns Phase 6.

This is a STUB with the frozen call signature so Member 1's async wiring
(app/jobs.py) runs end-to-end today. Member 2 replaces the body with the real
CP-SAT model (hard constraints, 3-term weighted objective, weekly/monthly
modes, warm-started incremental re-solve, solver time limit).

Contract — must keep this shape:
    solve(request: dict, db: Session) -> dict with keys:
        plan_id: int
        metrics: dict
        solver_version: str
"""
from datetime import datetime, timedelta, timezone

from app.models import HorizonType, Plan


def solve(request: dict, db=None) -> dict:
    """PLACEHOLDER solve — creates an empty Plan row and returns stub metrics.
    Replace with the real OR-Tools CP-SAT solve. Do NOT change the return keys."""
    horizon = request.get("horizon_type", HorizonType.weekly.value)
    plan = Plan(
        horizon_type=horizon,
        generated_at=datetime.now(timezone.utc),
        locked_until=datetime.now(timezone.utc) + timedelta(hours=request.get("lock_first_hours", 48)),
        status="proposed",
    )
    if db is not None:
        db.add(plan)
        db.flush()

    return {
        "plan_id": plan.plan_id if db is not None else None,
        "solver_version": "STUB-not-yet-implemented",
        "metrics": {
            "note": "stub solve — Member 2 to implement OR-Tools CP-SAT",
            "tasks_scheduled": 0,
            "bundles_used": 0,
        },
    }
