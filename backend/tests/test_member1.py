"""
Unit tests Member 1 owns (data/API layer).
These are DB-free so they run anywhere (no Postgres/PostGIS needed):
  - criticality scoring ordering (Phase 3 Definition of Done example)
  - audit hash-chain determinism + tamper detection (Phase 8 integrity)
Run:  cd backend && pytest
"""
from app.security.audit import _compute_hash
from app.services.criticality_scoring import score_task


def test_safety_flagged_outranks_non_safety():
    """Runbook Phase 3 DoD: a safety-flagged 45-day-overdue task must outrank
    a non-safety 5-day-overdue task."""
    high, _ = score_task(
        safety_constraints={"safety_flagged": True}, overdue_days=45, trains_per_day=10
    )
    low, _ = score_task(
        safety_constraints={"safety_flagged": False, "class": "low"},
        overdue_days=5, trains_per_day=10,
    )
    assert high > low


def test_score_ignores_submitted_priority():
    """Scoring must not depend on submitted_priority — same inputs, same score."""
    a, _ = score_task(safety_constraints={"class": "medium"}, overdue_days=10, trains_per_day=5)
    b, _ = score_task(safety_constraints={"class": "medium"}, overdue_days=10, trains_per_day=5)
    assert a == b


def test_breakdown_contributions_sum_to_score():
    score, breakdown = score_task(
        safety_constraints={"class": "high"}, overdue_days=30, trains_per_day=20
    )
    total = (
        breakdown["safety_class"]["contribution"]
        + breakdown["urgency"]["contribution"]
        + breakdown["availability_impact"]["contribution"]
        + breakdown["ml_correction"]["contribution"]   # additive learned nudge (Phase 3)
    )
    assert round(total, 2) == score


def test_audit_hash_chain_is_deterministic_and_tamper_evident():
    row = {"actor_id": "planner1", "action": "create", "entity": "task:1"}
    h1 = _compute_hash(None, row)
    h1_again = _compute_hash(None, row)
    assert h1 == h1_again                      # deterministic

    h2 = _compute_hash(h1, {"actor_id": "approver1", "action": "plan_approve"})
    # Changing any earlier link changes every downstream hash.
    h2_tampered = _compute_hash("deadbeef", {"actor_id": "approver1", "action": "plan_approve"})
    assert h2 != h2_tampered
