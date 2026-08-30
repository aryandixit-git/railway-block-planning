"""
Criticality scoring — Member 2 (AI/ML), Phase 3.

Two layers, per Master Plan §4:
  1. A TRANSPARENT weighted scorecard (the base score, unchanged from the
     reference impl):  score = 0.5*safety + 0.3*urgency + 0.2*availability_impact
  2. An ADDITIVE, learned correction term, capped at ±10 points (required by the
     Team-of-3 runbook, Day 3). It is a *correction on top of* the transparent
     score — never a replacement — so explainability survives: the breakdown
     always shows the base contributions AND the correction separately.

NEVER reads submitted_priority — an independent, AI-computed ranking is the point.

The correction is deterministic (fixed seed + fixed synthetic training set) and
degrades gracefully: if xgboost/numpy aren't importable, an identical closed-form
residual is used, so the backend and the DB-free tests both stay functional.
Return shape (score, breakdown) is stable — the dashboard depends on it.
"""
from typing import Any, Dict, Optional, Tuple

W_SAFETY, W_URGENCY, W_IMPACT = 0.5, 0.3, 0.2
CORRECTION_CAP = 10.0           # ±10 points, hard cap (runbook Phase 3)
_SEED = 26027

_SAFETY_CLASS = {"safety_flagged": 100, "high": 75, "medium": 50, "low": 25}

# Lazy singleton for the trained booster (None until first use; False = unavailable).
_MODEL: Any = None


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


# --------------------------------------------------------------------------- #
# Base transparent scorecard
# --------------------------------------------------------------------------- #
def _safety_class_score(safety_constraints: Optional[Dict[str, Any]]) -> float:
    if not safety_constraints:
        return float(_SAFETY_CLASS["low"])
    if safety_constraints.get("safety_flagged"):
        return float(_SAFETY_CLASS["safety_flagged"])
    return float(_SAFETY_CLASS.get(safety_constraints.get("class", "low"), 25))


def _urgency_score(overdue_days: int) -> float:
    return min(overdue_days / 60.0 * 100.0, 100.0)


def _availability_impact_score(trains_per_day: Optional[int]) -> float:
    if not trains_per_day:
        return 0.0
    return min(trains_per_day / 20.0 * 100.0, 100.0)


# --------------------------------------------------------------------------- #
# Learned correction layer (XGBoost, additive, capped ±10)
# --------------------------------------------------------------------------- #
def _target_residual(safety: float, urgency: float, impact: float) -> float:
    """Domain hypothesis the correction encodes (documented ASSUMPTION):
      * a task that is BOTH highly overdue AND on a high-traffic block is
        disproportionately more critical than the linear sum implies
        (compounding operational risk), and
      * among non-safety tasks, extreme tail-urgency deserves a small extra nudge.
    Centered so the mean correction is ~0 and clipped to the ±10 cap."""
    u, im, sf = urgency / 100.0, impact / 100.0, safety / 100.0
    bonus = 14.0 * u * im + 3.0 * (u ** 2) * (1.0 - sf)
    return _clip(bonus - 3.5, -CORRECTION_CAP, CORRECTION_CAP)


def _train_model():
    """Fit a small gradient-boosted regressor on a synthetic residual dataset.
    Returns the booster, or False if xgboost/numpy are unavailable."""
    try:
        import numpy as np
        from xgboost import XGBRegressor
    except Exception:  # noqa: BLE001 — any import/runtime issue -> closed-form fallback
        return False

    rng = np.random.default_rng(_SEED)
    n = 3000
    safety = rng.choice([25.0, 50.0, 75.0, 100.0], size=n)
    urgency = rng.uniform(0.0, 100.0, size=n)
    impact = rng.uniform(0.0, 100.0, size=n)
    X = np.column_stack([safety, urgency, impact])
    y = np.array([_target_residual(s, u, i) for s, u, i in zip(safety, urgency, impact)])

    model = XGBRegressor(
        n_estimators=80, max_depth=3, learning_rate=0.15,
        subsample=1.0, random_state=_SEED, n_jobs=1, verbosity=0,
    )
    model.fit(X, y)
    return model


def _ml_correction(safety: float, urgency: float, impact: float) -> float:
    """Additive correction in [-CAP, +CAP]. Uses the trained booster when
    available, else the identical closed-form residual."""
    global _MODEL
    if _MODEL is None:
        _MODEL = _train_model()
    if _MODEL is False:
        return round(_target_residual(safety, urgency, impact), 2)
    try:
        import numpy as np
        pred = float(_MODEL.predict(np.array([[safety, urgency, impact]]))[0])
    except Exception:  # noqa: BLE001
        pred = _target_residual(safety, urgency, impact)
    return round(_clip(pred, -CORRECTION_CAP, CORRECTION_CAP), 2)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def score_task(
    *,
    safety_constraints: Optional[Dict[str, Any]],
    overdue_days: int,
    trains_per_day: Optional[int] = None,
    apply_ml_correction: bool = True,
) -> Tuple[float, Dict[str, Any]]:
    """Return (computed_criticality_score, breakdown_dict).

    score = base transparent scorecard + additive ML correction (capped ±10).
    Set apply_ml_correction=False for the pure base score.
    """
    safety = _safety_class_score(safety_constraints)
    urgency = _urgency_score(overdue_days)
    impact = _availability_impact_score(trains_per_day)

    # Round each factor's contribution ONCE, then derive base_score and score
    # from those same rounded parts. This guarantees the breakdown the dashboard
    # renders always sums back to the score exactly — for every input, not just
    # rounding-lucky ones. (round(a,2)+round(b,2) != round(a+b,2) in general.)
    c_safety = round(W_SAFETY * safety, 2)
    c_urgency = round(W_URGENCY * urgency, 2)
    c_impact = round(W_IMPACT * impact, 2)
    correction = round(_ml_correction(safety, urgency, impact), 2) if apply_ml_correction else 0.0

    base = round(c_safety + c_urgency + c_impact, 2)
    score = round(base + correction, 2)

    breakdown = {
        "safety_class": {"value": safety, "weight": W_SAFETY, "contribution": c_safety},
        "urgency": {"value": round(urgency, 2), "weight": W_URGENCY, "contribution": c_urgency},
        "availability_impact": {"value": round(impact, 2), "weight": W_IMPACT, "contribution": c_impact},
        "ml_correction": {
            "value": correction, "weight": 1.0, "contribution": correction,
            "capped_at": CORRECTION_CAP,
            "method": "xgboost" if (_MODEL not in (None, False)) else "closed-form-fallback",
            "note": "additive learned nudge; compounding overdue×traffic risk",
        },
        "base_score": base,
        "score": score,
    }
    return score, breakdown
