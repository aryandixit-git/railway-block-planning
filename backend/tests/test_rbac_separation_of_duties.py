"""
Separation of duties, pinned as a test.

The rule: the roles that PRODUCE a plan (engineer/planner/controller) are not the
role that JUDGES it (approver), and the auditor only ever reads. So the three
production write paths must refuse the approver and the auditor:

  POST /maintenance      -> engineer, planner, controller
  POST /optimization/run -> planner, controller
  POST /simulation/run   -> planner, controller

while the approver keeps every read it needs to review what it signs.

Two things this test has to work around:
  * Both /run endpoints enqueue to Redis, so the queues are monkeypatched with a
    recorder — the point is that the allowed role CLEARS THE GATE, not that RQ
    works.
  * Both are @limiter.limit("5/minute") with no test bypass. A 403 from
    require_role fires during dependency resolution, before the limiter wrapper
    runs, so only the allowed-role calls count against the budget: this module
    spends 2 of 5 per endpoint.
"""
import os

# Force SQLite BEFORE importing app.* (models.IS_SQLITE swaps the PostGIS column).
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"

from datetime import datetime  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Block,
    HorizonType,
    OptimizationRun,
    Plan,
    RailwaySection,
    Track,
    User,
    UserRole,
)
from app.security.auth import get_current_user  # noqa: E402

_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    future=True,
)
TestSession = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)

# Valid bodies throughout, so a 403 can only mean RBAC and never a 422.
NEW_TASK = {
    "source_system": "TMS",
    "asset_type": "track",
    "section_id": 1,
    "block_id": 1000,
    "submitted_priority": 3,
    "estimated_duration": 90,
    "overdue_days": 10,
}
OPT_RUN = {"horizon_type": "weekly", "lock_first_hours": 48}
SIM_RUN = {"plan_id": 1}

PRODUCERS = [UserRole.engineer, UserRole.planner, UserRole.controller]
REVIEWERS = [UserRole.approver, UserRole.auditor]

# require_role() puts sorted(allowed) in the 403 detail, so asserting on it pins
# the exact policy: re-adding the approver to either list fails these tests.
MAY_RAISE = "Requires one of roles: ['controller', 'engineer', 'planner']"
MAY_RUN = "Requires one of roles: ['controller', 'planner']"


class _FakeQueue:
    """Stands in for an RQ queue: records the enqueue instead of needing Redis."""

    def __init__(self):
        self.jobs = []

    def enqueue(self, func, *args, **kwargs):
        self.jobs.append((getattr(func, "__name__", str(func)), args))
        return type("Job", (), {"id": f"fake-{len(self.jobs)}"})()


def _seed(db):
    db.add_all([
        RailwaySection(section_id=1, name="Ghaziabad-Aligarh"),
        Track(track_id=100, section_id=1, line_number=1),
        Block(block_id=1000, track_id=100,
              start_time=datetime(2026, 9, 1, 22, 30),
              end_time=datetime(2026, 9, 2, 1, 30)),
        OptimizationRun(run_id=1, status="done", horizon_type=HorizonType.weekly,
                        output_hash="a" * 64, metrics={"blocks_used": 3}),
        Plan(plan_id=1, horizon_type=HorizonType.weekly, run_id=1),
    ])
    db.commit()


@pytest.fixture()
def as_role(monkeypatch):
    """Yields a factory: as_role(UserRole.x) -> TestClient signed in as that role."""
    Base.metadata.create_all(_engine)
    db = TestSession()
    _seed(db)

    opt_q, sim_q = _FakeQueue(), _FakeQueue()
    monkeypatch.setattr("app.routers.optimization.optimization_queue", opt_q)
    monkeypatch.setattr("app.routers.simulation.simulation_queue", sim_q)

    app.dependency_overrides[get_db] = lambda: TestSession()

    def _sign_in(role: UserRole) -> TestClient:
        app.dependency_overrides[get_current_user] = lambda: User(
            id=1, username=f"{role.value}1", hashed_password="x", role=role
        )
        return TestClient(app)

    _sign_in.queues = {"optimization": opt_q, "simulation": sim_q}
    try:
        yield _sign_in
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(_engine)


# ----------------------------- the write paths ------------------------------
@pytest.mark.parametrize("role", REVIEWERS)
def test_reviewers_cannot_raise_a_maintenance_request(as_role, role):
    resp = as_role(role).post("/maintenance", json=NEW_TASK)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == MAY_RAISE


@pytest.mark.parametrize("role", REVIEWERS)
def test_reviewers_cannot_run_the_optimizer(as_role, role):
    resp = as_role(role).post("/optimization/run", json=OPT_RUN)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == MAY_RUN
    # Nothing was enqueued and no run row was created by a refused call.
    assert as_role.queues["optimization"].jobs == []


@pytest.mark.parametrize("role", REVIEWERS)
def test_reviewers_cannot_run_a_simulation(as_role, role):
    resp = as_role(role).post("/simulation/run", json=SIM_RUN)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == MAY_RUN
    assert as_role.queues["simulation"].jobs == []


@pytest.mark.parametrize("role", PRODUCERS)
def test_producers_can_raise_a_maintenance_request(as_role, role):
    resp = as_role(role).post("/maintenance", json=NEW_TASK)
    assert resp.status_code == 201, resp.text
    # And the score is computed on ingest, not taken from submitted_priority.
    assert resp.json()["computed_criticality_score"] is not None


@pytest.mark.parametrize("role", [UserRole.planner, UserRole.controller])
def test_planner_and_controller_can_start_a_run(as_role, role):
    """2 of the 5/minute budget for each endpoint — see the module docstring."""
    opt = as_role(role).post("/optimization/run", json=OPT_RUN)
    assert opt.status_code == 202, opt.text
    assert opt.json()["status"] == "queued"

    sim = as_role(role).post("/simulation/run", json=SIM_RUN)
    assert sim.status_code == 202, sim.text

    assert [j[0] for j in as_role.queues["optimization"].jobs] == ["run_optimization_job"]
    assert [j[0] for j in as_role.queues["simulation"].jobs] == ["run_simulation_job"]


def test_engineer_cannot_run_the_optimizer(as_role):
    """The engineer raises work; building the plan is planner/controller work."""
    assert as_role(UserRole.engineer).post("/optimization/run", json=OPT_RUN).status_code == 403


# ------------------------------ the read paths ------------------------------
def test_approver_can_still_read_everything_it_signs(as_role):
    """Barring the approver from producing plans must not blind it: it has to be
    able to review the run, its simulation evidence, the backlog and the audit
    chain before it decides."""
    client = as_role(UserRole.approver)
    assert client.get("/optimization/1").status_code == 200
    assert client.get("/simulation/1").status_code == 200
    assert client.get("/maintenance/ranked").status_code == 200
    assert client.get("/audit/log").status_code == 200
    assert client.get("/audit/verify").json() == {"intact": True}


def test_auditor_is_read_only_but_not_locked_out(as_role):
    client = as_role(UserRole.auditor)
    assert client.get("/optimization/1").status_code == 200
    assert client.get("/audit/verify").status_code == 200
