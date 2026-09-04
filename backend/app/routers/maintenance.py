"""
Maintenance router (Phase 2 CRUD + Phase 3 ranked endpoint wiring).

POST persists a computed criticality score + breakdown immediately, so the
backlog is always ranked by an independent score (never submitted_priority).
GET /maintenance/ranked powers the explainability table (Member 3's UI).

RBAC — separation of duties, same rule as optimization.py: the roles that REVIEW
work (approver, auditor) must not be able to originate it. Raising a request
seeds the backlog the optimizer plans from, so it is a write reserved for the
field and planning roles. Reads stay open to every signed-in role: everyone
shares one operating picture, only the write is withheld.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MaintenanceTask, TrainSchedule, Block, Track, UserRole
from app.schemas import MaintenanceCreate, MaintenanceOut
from app.security.audit import log_action
from app.security.auth import get_current_user, require_role
from app.services.criticality_scoring import score_task

router = APIRouter(prefix="/maintenance", tags=["maintenance"])


def _trains_per_day_for_block(db: Session, block_id: int | None) -> int:
    """Rough traffic-importance proxy for the availability_impact factor."""
    if not block_id:
        return 0
    block = db.get(Block, block_id)
    if not block:
        return 0
    track = db.get(Track, block.track_id)
    if not track:
        return 0
    # Count schedules whose route touches this section (simplified proxy).
    return (
        db.query(TrainSchedule)
        .count()
    )


def _apply_score(db: Session, task: MaintenanceTask) -> None:
    tpd = _trains_per_day_for_block(db, task.block_id)
    score, breakdown = score_task(
        safety_constraints=task.safety_constraints,
        overdue_days=task.overdue_days or 0,
        trains_per_day=tpd,
    )
    task.computed_criticality_score = score
    task.criticality_breakdown = breakdown


@router.get("", response_model=List[MaintenanceOut])
def list_maintenance(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return db.query(MaintenanceTask).all()


@router.get("/ranked", response_model=List[MaintenanceOut])
def ranked_maintenance(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return (
        db.query(MaintenanceTask)
        .order_by(MaintenanceTask.computed_criticality_score.desc().nullslast())
        .all()
    )


@router.get("/{task_id}", response_model=MaintenanceOut)
def get_maintenance(task_id: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    task = db.get(MaintenanceTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("", response_model=MaintenanceOut, status_code=201)
def create_maintenance(
    payload: MaintenanceCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(UserRole.planner, UserRole.controller, UserRole.engineer)),
):
    task = MaintenanceTask(**payload.model_dump())
    _apply_score(db, task)
    db.add(task)
    db.flush()
    log_action(
        db,
        actor_id=user.username,
        action="create",
        entity=f"maintenance_task:{task.task_id}",
        after={"source_system": task.source_system.value,
               "score": task.computed_criticality_score},
    )
    db.commit()
    db.refresh(task)
    return task
