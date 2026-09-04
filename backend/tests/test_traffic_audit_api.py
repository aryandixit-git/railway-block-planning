"""
HTTP integration tests for the two endpoints that take the frontend's Traffic
and Audit-log views off mock data:
  * GET /traffic/recommendations  (app/routers/traffic.py)
  * GET /audit/log                (app/main.py)

Runs on an in-memory SQLite DB with the auth dependency overridden, so it needs
no Postgres/PostGIS and no real JWT — matching the repo's SQLite-compat path.
"""
import os

# Force SQLite BEFORE importing app.* so models.IS_SQLITE swaps the PostGIS
# geometry column to Text and the tables create cleanly on SQLite.
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"

from datetime import datetime  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.security.audit import log_action  # noqa: E402
from app.security.auth import get_current_user  # noqa: E402
from app.models import (  # noqa: E402
    AlternateRoute,
    Block,
    CorridorType,
    MaintenanceTask,
    RailwaySection,
    Route,
    RouteSection,
    SourceSystem,
    Track,
    Train,
    TrainCategory,
    TrainSchedule,
    User,
    UserRole,
)

# One shared in-memory connection for the whole module (StaticPool), so the app
# session and the seed session see the same tables + rows.
_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    future=True,
)
TestSession = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)

D1 = datetime(2026, 9, 1)
D2 = datetime(2026, 9, 2)


def _seed(db):
    """Three scenarios: a double-line block with a free parallel line (-> reroute),
    a single-line block with no alternate (-> reschedule), and a double-line block
    whose task carries a MULTI-DAY preferred_window, which must not be mistaken for
    the possession itself (-> still reroute)."""
    db.add_all([
        RailwaySection(section_id=1, name="Ghaziabad-Aligarh"),
        RailwaySection(section_id=2, name="Itarsi-Bhopal"),
        RailwaySection(section_id=3, name="Kanpur-Tundla"),
        Track(track_id=100, section_id=1, line_number=1),
        Track(track_id=200, section_id=2, line_number=1),
        Track(track_id=300, section_id=3, line_number=1),
        # route 10 double-line (served by section 1); 11 is its free alternate.
        Route(route_id=10, corridor_type=CorridorType.double_line),
        Route(route_id=11, corridor_type=CorridorType.double_line),
        Route(route_id=20, corridor_type=CorridorType.single_line),
        # Section 3's up/down pair, both physically on the section.
        Route(route_id=30, corridor_type=CorridorType.double_line),
        Route(route_id=31, corridor_type=CorridorType.double_line),
        AlternateRoute(id=1, route_id=10, alternate_route_id=11),
        AlternateRoute(id=2, route_id=30, alternate_route_id=31),
        # Geographic link: only route 10 traverses section 1; route 20 section 2.
        RouteSection(id=1, route_id=10, section_id=1),
        RouteSection(id=2, route_id=20, section_id=2),
        RouteSection(id=3, route_id=30, section_id=3),
        RouteSection(id=4, route_id=31, section_id=3),
        Train(train_id=12312, train_category=TrainCategory.passenger, priority=1),
        Train(train_id=51188, train_category=TrainCategory.passenger, priority=2),
        Train(train_id=88001, train_category=TrainCategory.passenger, priority=1),
        Train(train_id=88002, train_category=TrainCategory.goods, priority=4),
        # 12312 clashes with the section-1 block; 51188 with the section-2 block.
        TrainSchedule(schedule_id=1, train_id=12312, route_id=10,
                      planned_departure=datetime(2026, 9, 1, 22, 0),
                      planned_arrival=datetime(2026, 9, 1, 23, 30)),
        TrainSchedule(schedule_id=2, train_id=51188, route_id=20,
                      planned_departure=datetime(2026, 9, 2, 1, 30),
                      planned_arrival=datetime(2026, 9, 2, 2, 30)),
        # 88001 sits inside block 3000's possession; 88002 runs on the parallel
        # line two days later — inside the task's envelope, outside the possession.
        TrainSchedule(schedule_id=3, train_id=88001, route_id=30,
                      planned_departure=datetime(2026, 9, 1, 23, 30),
                      planned_arrival=datetime(2026, 9, 2, 0, 30)),
        TrainSchedule(schedule_id=4, train_id=88002, route_id=31,
                      planned_departure=datetime(2026, 9, 3, 10, 0),
                      planned_arrival=datetime(2026, 9, 3, 11, 0)),
        Block(block_id=1000, track_id=100,
              start_time=datetime(2026, 9, 1, 22, 30),
              end_time=datetime(2026, 9, 2, 3, 15)),
        Block(block_id=2000, track_id=200,
              start_time=datetime(2026, 9, 2, 1, 0),
              end_time=datetime(2026, 9, 2, 4, 0)),
        Block(block_id=3000, track_id=300,
              start_time=datetime(2026, 9, 1, 23, 0),
              end_time=datetime(2026, 9, 2, 2, 0)),
        MaintenanceTask(task_id=1, source_system=SourceSystem.TDMS, asset_type="rail",
                        section_id=1, block_id=1000, estimated_duration=90, status="pending"),
        MaintenanceTask(task_id=2, source_system=SourceSystem.TMS, asset_type="ohe",
                        section_id=2, block_id=2000, estimated_duration=120, status="pending",
                        preferred_window={"start": "2026-09-02T00:00:00",
                                          "end": "2026-09-02T06:00:00"}),
        MaintenanceTask(task_id=3, source_system=SourceSystem.TMS, asset_type="track",
                        section_id=3, block_id=3000, estimated_duration=60, status="pending",
                        preferred_window={"start": "2026-09-01T23:00:00",
                                          "end": "2026-09-04T23:00:00"}),
    ])
    db.commit()


@pytest.fixture()
def client():
    Base.metadata.create_all(_engine)
    db = TestSession()
    _seed(db)

    app.dependency_overrides[get_db] = lambda: TestSession()
    app.dependency_overrides[get_current_user] = lambda: User(
        id=1, username="auditor.demo", hashed_password="x", role=UserRole.approver
    )
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(_engine)


def test_traffic_recommendations_reroute_and_reschedule(client):
    resp = client.get("/traffic/recommendations")
    assert resp.status_code == 200
    recs = resp.json()
    by_block = {r["block_id"]: r for r in recs}
    assert set(by_block) == {1000, 2000, 3000}

    # Double-line block -> reroute the affected train onto the free alternate.
    reroute = by_block[1000]
    assert reroute["recommendation_type"] == "reroute"
    assert reroute["section_id"] == 1
    assert reroute["section_name"] == "Ghaziabad-Aligarh"
    assert reroute["corridor_type"] == "double_line"
    assert 12312 in reroute["affected_train_ids"]
    assert reroute["window"]["start"] == "2026-09-01T22:30:00"
    assert {"train_id": 12312, "from_route_id": 10, "alternate_route_id": 11} \
        in reroute["details"]["reroutes"]

    # Single-line block -> no alternate, so reschedule to an off-peak window.
    reschedule = by_block[2000]
    assert reschedule["recommendation_type"] == "reschedule"
    assert reschedule["corridor_type"] == "single_line"
    assert 51188 in reschedule["affected_train_ids"]
    assert reschedule["details"]["suggested_window"] is not None

    # Most disruptive first: reroute is listed ahead of reschedule.
    assert recs[0]["block_id"] == 1000


def test_multiday_preferred_window_does_not_hide_a_free_parallel_line(client):
    """Regression: a task's preferred_window is the span the work is ALLOWED to
    land in (2-5 days in the seeded data), not the possession. Using it as the
    occupancy window marked every train on the section as affected and asked
    whether the parallel line was empty for days, so no double-line block could
    ever be rerouted."""
    recs = {r["block_id"]: r for r in client.get("/traffic/recommendations").json()}
    rec = recs[3000]

    # The window reported is the block's own three hours, not the 3-day envelope.
    assert rec["window"] == {"start": "2026-09-01T23:00:00",
                             "end": "2026-09-02T02:00:00"}
    # Only the train inside the possession counts; 88002 runs two days later.
    assert rec["affected_train_ids"] == [88001]
    # And with the parallel line clear for those three hours, it reroutes.
    assert rec["recommendation_type"] == "reroute"
    assert {"train_id": 88001, "from_route_id": 30, "alternate_route_id": 31} \
        in rec["details"]["reroutes"]


def test_audit_log_lists_recent_first_and_paginates(client):
    db = TestSession()
    for i in range(3):
        log_action(db, actor_id=f"actor{i}", action="test.action", entity=f"e:{i}")
    db.commit()
    db.close()

    resp = client.get("/audit/log", params={"limit": 2})
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 2
    # Most recent first (id desc) and hash-chain fields surfaced.
    assert rows[0]["id"] > rows[1]["id"]
    assert rows[0]["entry_hash"] and "actor_id" in rows[0]

    # Offset paginates past the first page.
    page2 = client.get("/audit/log", params={"limit": 2, "offset": 2}).json()
    assert len(page2) == 1

    # The chain the listing exposes still verifies as intact.
    assert client.get("/audit/verify").json() == {"intact": True}
