"""
Pydantic schemas — request/response shapes with STRICT bounds/enums on every
field (Master Plan §11 "API": reject bad input before it reaches the solver/DB).
These are the API contract Members 2 & 3 build against — keep shapes stable.
"""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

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
    # GeoJSON LineString (from PostGIS ST_AsGeoJSON, or parsed from stored WKT on
    # the SQLite path). None when the section has no geometry.
    geometry: Optional[Dict[str, Any]] = None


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


class MaintenanceStatusUpdate(BaseModel):
    """Field-execution progress reported by whoever is doing the work.

    A closed vocabulary, not free text: the solver and the traffic engine branch
    on these values, so an arbitrary string would silently opt a task out of
    (or back into) planning. The legal moves between them live in
    routers/maintenance.py.
    """
    status: Literal["pending", "working", "completed"]
    note: Optional[str] = Field(default=None, max_length=500)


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
class EmergencyEvent(BaseModel):
    """An unplanned disturbance injected for event-triggered re-optimization
    (Master Plan §6). Modelled as an emergency possession: a forced, top-priority
    task on the affected section that the solver must schedule and reshuffle the
    plan around. All bounds enforced here before it reaches the solver.

    Which fields reach the CP-SAT model: `section_id` picks the affected track,
    `estimated_duration` is the interval length, and `crew` is real demand against
    the AddCumulative crew pool (clamped to capacity — asking for more crew than
    exists would make the model infeasible rather than contended). `asset_type`
    and `note` are label/audit only: they are echoed into metrics["event"] for the
    UI and the plan record, and deliberately do not influence the solve."""
    section_id: int = Field(gt=0)
    asset_type: str = Field(default="Emergency possession", min_length=1, max_length=40)
    estimated_duration: int = Field(default=120, gt=0, le=1440)   # minutes, <= 24h
    crew: int = Field(default=1, ge=0, le=50)
    note: Optional[str] = Field(default=None, max_length=200)


class OptimizationRequest(BaseModel):
    """Every field here changes the solve. `lock_first_hours` is a hard constraint
    on non-forced work (forced safety/overdue tasks stay free so the must-schedule
    rule can never become infeasible); `section_ids` scopes by track ownership, not
    by the task's own section column."""
    horizon_type: HorizonType = HorizonType.weekly
    section_ids: Optional[List[int]] = None       # scope; None = whole network
    lock_first_hours: int = Field(default=48, ge=0, le=720)
    # Event-triggered warm-start re-optimization (§6). Both optional — omitted =
    # a normal cold solve, so existing callers are unaffected.
    warm_start_from_run_id: Optional[int] = Field(default=None, gt=0)
    event: Optional[EmergencyEvent] = None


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


# ----------------------- Traffic & route response --------------------------
# Enriched wrapper over optimization.traffic_engine.recommend_traffic_response:
# the engine returns route-level reroutes and no geography, so the router adds
# section_id/name, corridor_type, an ISO window, and expands each reroute to the
# specific trains riding that route. Shapes match the frontend TrafficView.
class TrafficReroute(BaseModel):
    train_id: int
    from_route_id: int
    alternate_route_id: int


class SuggestedWindow(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None
    expected_conflicts: Optional[int] = None


class TrafficDetails(BaseModel):
    reroutes: Optional[List[TrafficReroute]] = None
    suggested_window: Optional[SuggestedWindow] = None
    reason: Optional[str] = None


class TrafficWindow(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None


class TrafficRecommendationOut(BaseModel):
    block_id: int
    section_id: Optional[int] = None
    section_name: Optional[str] = None
    corridor_type: str
    recommendation_type: str
    affected_train_ids: List[int]
    window: TrafficWindow
    details: TrafficDetails


# ------------------------------- Audit log ----------------------------------
class AuditEntryOut(BaseModel):
    model_config = ORM
    id: int
    actor_id: str
    action: str
    entity: str
    timestamp: datetime
    entry_hash: Optional[str] = None
    prev_hash: Optional[str] = None
