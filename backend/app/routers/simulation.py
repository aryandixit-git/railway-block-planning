"""
Simulation router (Phase 7 wiring — Member 1 owns the async wiring; Member 3
owns the SimPy model). POST enqueues a baseline-vs-optimized comparison job.
Rate-limited like optimization.

RBAC mirrors optimization.py: running a simulation is plan-production work, so it
is planner/controller only. The approver keeps the GET so it can read the
baseline-vs-optimized evidence attached to the plan it is judging.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.jobs import run_simulation_job
from app.limiter import limiter
from app.models import OptimizationRun, Plan, UserRole
from app.queue import simulation_queue
from app.schemas import OptimizationResult, RunAccepted, SimulationRequest
from app.security.auth import require_role

router = APIRouter(prefix="/simulation", tags=["simulation"])


@router.post("/run", response_model=RunAccepted, status_code=202)
@limiter.limit("5/minute")
def start_simulation(
    request: Request,
    body: SimulationRequest,
    db: Session = Depends(get_db),
    _=Depends(require_role(UserRole.planner, UserRole.controller)),
):
    if not db.get(Plan, body.plan_id):
        raise HTTPException(status_code=404, detail="Plan not found")
    run = OptimizationRun(status="queued")
    db.add(run)
    db.flush()
    db.commit()
    try:
        simulation_queue.enqueue(run_simulation_job, run.run_id, body.plan_id)
    except Exception:
        import threading
        threading.Thread(target=run_simulation_job, args=(run.run_id, body.plan_id), daemon=True).start()
    return RunAccepted(run_id=run.run_id, status="queued")


@router.get("/{run_id}", response_model=OptimizationResult)
def get_simulation(run_id: int, db: Session = Depends(get_db),
                   _=Depends(require_role(UserRole.planner, UserRole.controller,
                                          UserRole.approver, UserRole.auditor))):
    run = db.get(OptimizationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run
