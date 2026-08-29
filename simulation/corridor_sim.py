"""
SimPy baseline-vs-optimized simulation — Member 3 owns Phase 7A.

STUB with the frozen call signature so Member 1's simulation job wiring
(app/jobs.py) runs today. Member 3 replaces the body with the real SimPy model.

Contract — must keep this shape:
    run_comparison(plan_id: int, db: Session) -> dict:
        {"baseline": {...metrics}, "optimized": {...metrics}}
Every metric here must be produced live by the sim — never hardcoded in the UI.
"""


def run_comparison(plan_id: int, db=None) -> dict:
    """PLACEHOLDER comparison. Replace with real SimPy baseline/optimized runs."""
    return {
        "plan_id": plan_id,
        "note": "stub simulation — Member 3 to implement SimPy corridor model",
        "baseline": {"total_delay_min": None, "blocks_used": None, "block_utilization_pct": None},
        "optimized": {"total_delay_min": None, "blocks_used": None, "block_utilization_pct": None},
    }
