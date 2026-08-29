"""
Pydantic schemas — request/response shapes with STRICT bounds/enums on every
field (Master Plan §11 "API": reject bad input before it reaches the solver/DB).
These are the API contract Members 2 & 3 build against — keep shapes stable.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    CorridorType,
    HorizonType,
    ResourceType,
    SourceSystem,
    TrainCategory,
    UserRole,
)

ORM = ConfigDict(from_attributes=True)


# ------------------------------- Sections -----------------------------------
class SectionOut(BaseModel):
    model_config = ORM
    section_id: int
    name: str


# ------------------------------- Blocks -------------------------------------
class BlockOut(BaseModel):
    model_config = ORM
    block_id: int
    track_id: int
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    availability_status: str


# --------------------------- Maintenance tasks ------------------------------
class MaintenanceCreate(BaseModel):
    source_system: SourceSystem
    asset_type: str = Field(min_length=1, max_length=40)
    section_id: int = Field(gt=0)
    block_id: Optional[int] = Field(default=None, gt=0)
    submitted_priority: int = Field(default=3, ge=1, le=5)
    estimated_duration: int = Field(gt=0, le=1440)          # minutes, <= 24h
    overdue_days: int = Field(default=0, ge=0, le=3650)
    required_resources: Optional[Dict[str, Any]] = None
    preferred_window: Optional[Dict[str, Any]] = None
    dependencies: Optional[List[int]] = None
    safety_constraints: Optional[Dict[str, Any]] = None
    compatibility_group: Optional[str] = Field(default=None, max_length=60)


class MaintenanceOut(BaseModel):
    model_config = ORM
    task_id: int
    source_system: SourceSystem
    asset_type: str
    section_id: int
    block_id: Optional[int]
    submitted_priority: int
    computed_criticality_score: Optional[float]
    criticality_breakdown: Optional[Dict[str, Any]]
    estimated_duration: int
    overdue_days: int
    safety_constraints: Optional[Dict[str, Any]]
    compatibility_group: Optional[str]
    status: str


# ------------------------------- Trains -------------------------------------
class TrainOut(BaseModel):
    model_config = ORM
    train_id: int
    train_category: TrainCategory
    type: Optional[str]
    priority: int


# ------------------------------- Routes -------------------------------------
class RouteOut(BaseModel):
    model_config = ORM
    route_id: int
    corridor_type: CorridorType


# ------------------------------- Resources ----------------------------------
class ResourceOut(BaseModel):
    model_config = ORM
    resource_id: int
    type: ResourceType
    availability: Optional[Any]


# ----------------------------- Auth / users ---------------------------------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    mfa_required: bool = False


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ORM
    id: int
    username: str
    role: UserRole
    department: Optional[str]
    mfa_enabled: bool


# ------------------- Optimization / simulation contracts --------------------
# The async job contract (Team-of-3 runbook Phase 6): POST returns a run_id,
# GET polls. Members 2 & 3 fill in the solve/sim internals; the SHAPES here
# are frozen so nobody builds against a guess.
class OptimizationRequest(BaseModel):
    horizon_type: HorizonType = HorizonType.weekly
    section_ids: Optional[List[int]] = None       # scope; None = whole network
    lock_first_hours: int = Field(default=48, ge=0, le=720)


class RunAccepted(BaseModel):
    run_id: int
    status: str


class OptimizationResult(BaseModel):
    model_config = ORM
    run_id: int
    status: str
    horizon_type: Optional[HorizonType]
    output_hash: Optional[str]
    metrics: Optional[Dict[str, Any]]
    created_at: datetime


class SimulationRequest(BaseModel):
    plan_id: int = Field(gt=0)


class ApprovalDecision(BaseModel):
    decision: str = Field(pattern="^(approve|modify|reject)$")
    note: Optional[str] = Field(default=None, max_length=1000)
    mfa_code: Optional[str] = Field(default=None, min_length=6, max_length=6)
    expected_output_hash: Optional[str] = None    # integrity check at approval time
