"""
Optimization router (Phase 6 async contract — Member 1 owns the wiring).

POST /optimization/run   -> enqueues an RQ job, returns run_id immediately.
GET  /optimization/{id}  -> polls status/result.
Rate-limited so a burst of heavy solves can't exhaust the workers (DoS guard).
The solve itself runs in the worker via app.jobs.run_optimization_job.

RBAC — separation of duties: planners and controllers PRODUCE plans, the approver
JUDGES them. So the approver is deliberately absent from POST /run and present on
GET /{id}: it must be able to read the plan it signs off on, but a role that can
generate the plan it then approves is its own counter-signature.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.jobs import run_optimization_job
from app.limiter import limiter
from app.models import OptimizationRun, UserRole
from app.queue import optimization_queue
from app.schemas import OptimizationRequest, OptimizationResult, RunAccepted
from app.security.audit import log_action
from app.security.auth import require_role

router = APIRouter(prefix="/optimization", tags=["optimization"])


@router.post("/run", response_model=RunAccepted, status_code=202)
@limiter.limit("5/minute")
def start_optimization(
    request: Request,
    body: OptimizationRequest,
    db: Session = Depends(get_db),
    user=Depends(require_role(UserRole.planner, UserRole.controller)),
):
    run = OptimizationRun(status="queued", horizon_type=body.horizon_type)
    db.add(run)
    db.flush()
    log_action(db, actor_id=user.username, action="optimization_run",
               entity=f"optimization_run:{run.run_id}", after=body.model_dump(mode="json"))
    db.commit()

    try:
        optimization_queue.enqueue(run_optimization_job, run.run_id, body.model_dump(mode="json"))
    except Exception:
        import threading
        threading.Thread(target=run_optimization_job, args=(run.run_id, body.model_dump(mode="json")), daemon=True).start()
    return RunAccepted(run_id=run.run_id, status="queued")


@router.get("/{run_id}", response_model=OptimizationResult)
def get_optimization(run_id: int, db: Session = Depends(get_db),
                     _=Depends(require_role(UserRole.planner, UserRole.controller,
                                            UserRole.approver, UserRole.auditor))):
    run = db.get(OptimizationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run
