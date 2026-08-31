"""
Job functions executed by the RQ worker (Phase 6 wiring — Member 1).

These own the plumbing around the solve/sim: create/update the run row,
snapshot + hash inputs and outputs (integrity, Master Plan §11), store metrics.
The actual algorithms live in:
  - optimization.scheduler   (Member 2)
  - simulation.corridor_sim  (Member 3)
so this file stays stable while they iterate on internals.
"""
import os
import sys
import hashlib
import json
from datetime import datetime, timezone

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app.database import SessionLocal
from app.models import OptimizationRun


def _sha256(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def run_optimization_job(run_id: int, request: dict) -> dict:
    """Enqueued by POST /optimization/run. Updates the OptimizationRun row."""
    db = SessionLocal()
    try:
        run = db.get(OptimizationRun, run_id)
        if run is None:
            return {"error": "run not found"}
        run.status = "running"
        run.input_snapshot_hash = _sha256(request)
        db.commit()

        # --- Member 2 boundary: OR-Tools CP-SAT solve -----------------------
        from optimization.scheduler import solve  # imported lazily

        result = solve(request, db=db)             # {"plan_id":..., "metrics":{...}, ...}

        # Link the persisted Plan back to this run so the approval workflow
        # (recommendations.py: Plan.run_id == run_id) can find it.
        plan_id = result.get("plan_id")
        if plan_id is not None:
            from app.models import Plan
            plan = db.get(Plan, plan_id)
            if plan is not None:
                plan.run_id = run_id

        run.status = "done"
        run.solver_version = result.get("solver_version", "ortools-cpsat")
        run.metrics = result.get("metrics", {})
        run.output_hash = _sha256(result)
        run.horizon_type = request.get("horizon_type")
        db.commit()
        return {"run_id": run_id, "status": "done", "output_hash": run.output_hash}
    except Exception as exc:  # noqa: BLE001 — record failure, don't crash the worker
        db.rollback()
        run = db.get(OptimizationRun, run_id)
        if run:
            run.status = "failed"
            run.metrics = {"error": str(exc)}
            db.commit()
        return {"run_id": run_id, "status": "failed", "error": str(exc)}
    finally:
        db.close()


def run_simulation_job(run_id: int, plan_id: int) -> dict:
    """Enqueued by POST /simulation/run. Baseline-vs-optimized comparison."""
    db = SessionLocal()
    try:
        run = db.get(OptimizationRun, run_id)
        if run:
            run.status = "running"
            db.commit()

        # --- Member 3 boundary: SimPy baseline vs optimized -----------------
        from simulation.corridor_sim import run_comparison  # lazy import

        comparison = run_comparison(plan_id, db=db)   # {"baseline":{...},"optimized":{...}}

        if run:
            run.status = "done"
            run.metrics = comparison
            run.output_hash = _sha256(comparison)
            db.commit()
        return {"run_id": run_id, "status": "done", "metrics": comparison}
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        run = db.get(OptimizationRun, run_id)
        if run:
            run.status = "failed"
            run.metrics = {"error": str(exc)}
            db.commit()
        return {"run_id": run_id, "status": "failed", "error": str(exc)}
    finally:
        db.close()
