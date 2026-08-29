"""
Criticality scoring — REFERENCE IMPLEMENTATION.

>>> OWNERSHIP: Member 2 (AI/ML) owns Phase 3. This is a working reference so
>>> Member 1's create/update endpoints can persist a score today. Member 2
>>> replaces/extends the internals (and adds the XGBoost correction layer).
>>> Keep the (score, breakdown) return shape stable — the UI depends on it.

Formula (Solo/Team runbook Phase 3):
    score = 0.5*safety_class + 0.3*urgency + 0.2*availability_impact   (all 0-100)
NEVER reads submitted_priority — an independent, AI-computed ranking is the point.
"""
from typing import Any, Dict, Tuple

W_SAFETY, W_URGENCY, W_IMPACT = 0.5, 0.3, 0.2

_SAFETY_CLASS = {"safety_flagged": 100, "high": 75, "medium": 50, "low": 25}


def _safety_class_score(safety_constraints: Dict[str, Any] | None) -> float:
    if not safety_constraints:
        return _SAFETY_CLASS["low"]
    if safety_constraints.get("safety_flagged"):
        return _SAFETY_CLASS["safety_flagged"]
    return float(_SAFETY_CLASS.get(safety_constraints.get("class", "low"), 25))


def _urgency_score(overdue_days: int) -> float:
    return min(overdue_days / 60.0 * 100.0, 100.0)


def _availability_impact_score(trains_per_day: int | None) -> float:
    # Normalize by traffic through the block; capped at 100. 20+ trains/day = max.
    if not trains_per_day:
        return 0.0
    return min(trains_per_day / 20.0 * 100.0, 100.0)


def score_task(
    *,
    safety_constraints: Dict[str, Any] | None,
    overdue_days: int,
    trains_per_day: int | None = None,
) -> Tuple[float, Dict[str, Any]]:
    """Return (computed_criticality_score, breakdown_dict)."""
    safety = _safety_class_score(safety_constraints)
    urgency = _urgency_score(overdue_days)
    impact = _availability_impact_score(trains_per_day)

    score = W_SAFETY * safety + W_URGENCY * urgency + W_IMPACT * impact
    breakdown = {
        "safety_class": {"value": safety, "weight": W_SAFETY, "contribution": W_SAFETY * safety},
        "urgency": {"value": urgency, "weight": W_URGENCY, "contribution": W_URGENCY * urgency},
        "availability_impact": {"value": impact, "weight": W_IMPACT, "contribution": W_IMPACT * impact},
        "score": round(score, 2),
    }
    return round(score, 2), breakdown
