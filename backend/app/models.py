"""
SQLAlchemy models — the 15 tables from the Master Implementation Plan §3,
plus a `users` table to back JWT/RBAC/MFA (Phase 8).

Naming follows the Solo/Team runbook Phase 2 field lists exactly so the rest
of the team builds against the same shapes.
"""
import enum
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


# ---- Enums (bounded values — also enforced again at the Pydantic layer) ----
class SourceSystem(str, enum.Enum):
    TMS = "TMS"      # Track Management System
    SMMS = "SMMS"    # Signalling Maintenance & Management System
    TDMS = "TDMS"    # Traction Distribution Management System


class TrainCategory(str, enum.Enum):
    passenger = "passenger"
    goods = "goods"


class CorridorType(str, enum.Enum):
    single_line = "single-line"
    double_line = "double-line"


class ResourceType(str, enum.Enum):
    crew = "crew"
    equipment = "equipment"


class HorizonType(str, enum.Enum):
    weekly = "weekly"
    monthly = "monthly"


class UserRole(str, enum.Enum):
    engineer = "engineer"
    planner = "planner"
    controller = "controller"
    approver = "approver"
    auditor = "auditor"


import os
from app.config import settings

IS_SQLITE = "sqlite" in settings.DATABASE_URL.lower()

class RailwaySection(Base):
    __tablename__ = "railway_sections"
    section_id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    # PostGIS LINESTRING in WGS84; nullable so a simplified schematic still loads.
    geometry = Column(Text if IS_SQLITE else Geometry(geometry_type="LINESTRING", srid=4326), nullable=True)

    tracks = relationship("Track", back_populates="section", cascade="all, delete-orphan")


class Track(Base):
    __tablename__ = "tracks"
    track_id = Column(Integer, primary_key=True)
    section_id = Column(Integer, ForeignKey("railway_sections.section_id"), nullable=False)
    line_number = Column(Integer, nullable=False, default=1)
    status = Column(String(30), nullable=False, default="operational")

    section = relationship("RailwaySection", back_populates="tracks")
    blocks = relationship("Block", back_populates="track", cascade="all, delete-orphan")


class Block(Base):
    __tablename__ = "blocks"
    block_id = Column(Integer, primary_key=True)
    track_id = Column(Integer, ForeignKey("tracks.track_id"), nullable=False)
    start_time = Column(DateTime, nullable=True)
    end_time = Column(DateTime, nullable=True)
    availability_status = Column(String(30), nullable=False, default="available")

    track = relationship("Track", back_populates="blocks")


class SignalAsset(Base):
    __tablename__ = "signal_assets"
    signal_id = Column(Integer, primary_key=True)
    block_id = Column(Integer, ForeignKey("blocks.block_id"), nullable=False)
    status = Column(String(30), nullable=False, default="ok")


class TractionAsset(Base):
    __tablename__ = "traction_assets"
    asset_id = Column(Integer, primary_key=True)
    block_id = Column(Integer, ForeignKey("blocks.block_id"), nullable=False)
    status = Column(String(30), nullable=False, default="ok")


# ======================== 6. Maintenance backlog ============================
class MaintenanceTask(Base):
    __tablename__ = "maintenance_tasks"
    task_id = Column(Integer, primary_key=True)
    # Named-system tagging — the TMS/SMMS/TDMS mapping (Master Plan §12).
    source_system = Column(Enum(SourceSystem), nullable=False)
    asset_type = Column(String(40), nullable=False)          # track / signal / traction
    section_id = Column(Integer, ForeignKey("railway_sections.section_id"), nullable=False)
    block_id = Column(Integer, ForeignKey("blocks.block_id"), nullable=True)

    # Input signal ONLY — never the final ranking (PRD FR2).
    submitted_priority = Column(Integer, nullable=False, default=3)
    # Written by Member 2's scoring service — the value the optimizer uses.
    computed_criticality_score = Column(Float, nullable=True)
    criticality_breakdown = Column(JSON, nullable=True)      # {criticality,urgency,impact,weights}

    estimated_duration = Column(Integer, nullable=False)      # minutes
    overdue_days = Column(Integer, nullable=False, default=0)
    required_resources = Column(JSON, nullable=True)
    preferred_window = Column(JSON, nullable=True)            # {"start": iso, "end": iso}
    dependencies = Column(JSON, nullable=True)               # [task_id, ...]
    safety_constraints = Column(JSON, nullable=True)         # {"safety_flagged": bool, "class": "..."}
    compatibility_group = Column(String(60), nullable=True)
    # Field-execution lifecycle: pending -> working -> completed (the engineer on
    # site drives it; see routers/maintenance.py for the legal transitions).
    # "completed" — not "complete" — because traffic.py already treats that
    # spelling as inactive, so finishing work also drops it from traffic advice.
    status = Column(String(30), nullable=False, default="pending")
    # Who last moved the status and when. Stored on the row (not only in the audit
    # log) so every other role sees the attribution inline without a log query.
    status_changed_by = Column(String(80), nullable=True)
    status_changed_at = Column(DateTime, nullable=True)


# ============================ 7-8. Trains ===================================
class Train(Base):
    __tablename__ = "trains"
    train_id = Column(Integer, primary_key=True)
    train_category = Column(Enum(TrainCategory), nullable=False)
    type = Column(String(40), nullable=True)
    priority = Column(Integer, nullable=False, default=3)

    schedules = relationship("TrainSchedule", back_populates="train", cascade="all, delete-orphan")


class TrainSchedule(Base):
    __tablename__ = "train_schedules"
    schedule_id = Column(Integer, primary_key=True)
    train_id = Column(Integer, ForeignKey("trains.train_id"), nullable=False)
    route_id = Column(Integer, ForeignKey("routes.route_id"), nullable=False)
    planned_departure = Column(DateTime, nullable=False)
    planned_arrival = Column(DateTime, nullable=False)

    train = relationship("Train", back_populates="schedules")


# ============================ 9-10. Routes ==================================
class Route(Base):
    __tablename__ = "routes"
    route_id = Column(Integer, primary_key=True)
    corridor_type = Column(Enum(CorridorType), nullable=False)


class AlternateRoute(Base):
    __tablename__ = "alternate_routes"
    id = Column(Integer, primary_key=True)
    route_id = Column(Integer, ForeignKey("routes.route_id"), nullable=False)
    alternate_route_id = Column(Integer, ForeignKey("routes.route_id"), nullable=False)


class RouteSection(Base):
    """Which sections a route traverses (many-to-many). This is the geographic
    link the traffic engine uses to scope 'affected trains' by LOCATION — a train
    is only disrupted by a maintenance block if its route actually passes through
    that block's section — instead of the earlier time-overlap-only proxy.
    `seq` optionally orders the sections along the route."""
    __tablename__ = "route_sections"
    id = Column(Integer, primary_key=True)
    route_id = Column(Integer, ForeignKey("routes.route_id"), nullable=False)
    section_id = Column(Integer, ForeignKey("railway_sections.section_id"), nullable=False)
    seq = Column(Integer, nullable=True)


# ============================ 11. Resources =================================
class Resource(Base):
    __tablename__ = "resources"
    resource_id = Column(Integer, primary_key=True)
    type = Column(Enum(ResourceType), nullable=False)
    availability = Column(JSON, nullable=True)   # [{"start": iso, "end": iso}, ...]


# ==================== 12. Compatibility matrix (safety) =====================
class CompatibilityMatrix(Base):
    """Hand-seeded safety claim (Phase 2). Which task-type pairs may share a
    block window. Treated as a HARD constraint by the optimizer — never random."""
    __tablename__ = "compatibility_matrix"
    id = Column(Integer, primary_key=True)
    task_type_a = Column(String(40), nullable=False)
    task_type_b = Column(String(40), nullable=False)
    compatible = Column(Boolean, nullable=False, default=False)
    conditions = Column(Text, nullable=True)   # e.g. "parallel" / "sequential" / de-energization note


# ============================ 13. Plans =====================================
class Plan(Base):
    __tablename__ = "plans"
    plan_id = Column(Integer, primary_key=True)
    horizon_type = Column(Enum(HorizonType), nullable=False)
    generated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    locked_until = Column(DateTime, nullable=True)
    status = Column(String(30), nullable=False, default="proposed")
    run_id = Column(Integer, ForeignKey("optimization_runs.run_id"), nullable=True)


# ==================== 14. Optimization runs (integrity) =====================
class OptimizationRun(Base):
    __tablename__ = "optimization_runs"
    run_id = Column(Integer, primary_key=True)
    input_snapshot_hash = Column(String(64), nullable=True)
    solver_version = Column(String(40), nullable=True)
    output_hash = Column(String(64), nullable=True)   # verified at approval time
    metrics = Column(JSON, nullable=True)
    status = Column(String(20), nullable=False, default="queued")  # queued/running/done/failed
    horizon_type = Column(Enum(HorizonType), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


# ==================== 15. Audit log (tamper-evident) ========================
class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    actor_id = Column(String(80), nullable=False)
    action = Column(String(60), nullable=False)
    entity = Column(String(60), nullable=False)
    before_state = Column(JSON, nullable=True)
    after_state = Column(JSON, nullable=True)
    timestamp = Column(DateTime, nullable=False, default=datetime.utcnow)
    plan_version_hash = Column(String(64), nullable=True)
    # Hash chain — each row commits to the previous row's hash (tamper-evidence).
    prev_hash = Column(String(64), nullable=True)
    entry_hash = Column(String(64), nullable=True)


# ==================== Auth support (backs Phase 8 RBAC/MFA) =================
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.planner)
    department = Column(String(40), nullable=True)
    # TOTP secret for step-up MFA on the approval endpoint.
    mfa_secret = Column(String(64), nullable=True)
    mfa_enabled = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
