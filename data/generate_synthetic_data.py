"""
Synthetic data generator (Phase 2, step 3 — Member 1).

Creates a small, realistic, clearly-SYNTHETIC dataset:
  - 2 sections: one single-line, one double-line (exercises Phase 5 fallback)
  - tracks, blocks, signal + traction assets
  - 24 maintenance tasks spread across TMS / SMMS / TDMS (~1/3 each)
  - 8 trains (passenger + goods) with a week of schedules
  - hand-seeded compatibility_matrix (a SAFETY claim — never randomized)
  - resources, routes, alternate routes
  - seed users for each role (with one MFA-enabled approver)

Run:  cd backend && python -m data.generate_synthetic_data
(or, from repo root with backend on PYTHONPATH)
NOTE: all data is fictional and labelled synthetic — not real IR data.
"""
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Allow running from repo root or backend/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import (  # noqa: E402
    AlternateRoute,
    Block,
    CompatibilityMatrix,
    CorridorType,
    MaintenanceTask,
    RailwaySection,
    Resource,
    ResourceType,
    Route,
    RouteSection,
    SignalAsset,
    SourceSystem,
    TractionAsset,
    Track,
    Train,
    TrainCategory,
    TrainSchedule,
    User,
    UserRole,
)
from app.security.auth import hash_password  # noqa: E402
from app.services.criticality_scoring import score_task  # noqa: E402

# The seeder drops/creates tables, which is DDL — the runtime app_user role
# deliberately lacks CREATE on schema public (least-privilege). So the seeder
# connects with the DDL-capable migration_url (superuser), NOT DATABASE_URL.
# The running API still uses app_user; only this admin/dev tool is privileged.
engine = create_engine(settings.migration_url, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

random.seed(26027)  # reproducible demo data
NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _reset(db):
    """Drop-and-recreate for a clean, repeatable demo dataset."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def seed_users(db):
    users = [
        ("engineer1", UserRole.engineer, "Track", False),
        ("planner1", UserRole.planner, "Planning", False),
        ("controller1", UserRole.controller, "Operations", False),
        ("approver1", UserRole.approver, "Operations", True),   # MFA-enabled
        ("auditor1", UserRole.auditor, "Compliance", False),
    ]
    for username, role, dept, mfa in users:
        u = User(
            username=username,
            hashed_password=hash_password("Demo@12345"),  # demo only — change for any pilot
            role=role,
            department=dept,
            mfa_enabled=mfa,
            # Fixed demo TOTP secret so the approver can be demoed reproducibly.
            mfa_secret="JBSWY3DPEHPK3PXP" if mfa else None,
        )
        db.add(u)
    db.flush()


def seed_network(db):
    """2 sections: section 1 = double-line (has alternate), section 2 = single-line.

    Each section carries a real WGS84 LINESTRING so the PostGIS geometry column is
    populated (not just present): Section A traces the Ghaziabad-Aligarh corridor,
    Section B the Itarsi-Bhopal corridor. geoalchemy2 stores these via GeomFromEWKT
    on PostGIS; on the SQLite compat path the column is Text and holds the raw WKT.
    """
    sec1 = RailwaySection(
        name="Section A (double-line)",
        geometry="SRID=4326;LINESTRING(77.42 28.67, 77.70 28.30, 78.08 27.88)",
    )
    sec2 = RailwaySection(
        name="Section B (single-line)",
        geometry="SRID=4326;LINESTRING(77.76 22.61, 77.58 22.94, 77.40 23.26)",
    )
    db.add_all([sec1, sec2])
    db.flush()

    tracks = []
    # Double-line section: two tracks. Single-line section: one track.
    for ln in (1, 2):
        tracks.append(Track(section_id=sec1.section_id, line_number=ln, status="operational"))
    tracks.append(Track(section_id=sec2.section_id, line_number=1, status="operational"))
    db.add_all(tracks)
    db.flush()

    blocks = []
    for tr in tracks:
        for b in range(3):  # 3 time-blocks per track across the day
            start = NOW + timedelta(hours=6 + b * 4)
            blocks.append(Block(
                track_id=tr.track_id,
                start_time=start,
                end_time=start + timedelta(hours=3),
                availability_status="available",
            ))
    db.add_all(blocks)
    db.flush()

    # A signal + traction asset on each block.
    for blk in blocks:
        db.add(SignalAsset(block_id=blk.block_id, status="ok"))
        db.add(TractionAsset(block_id=blk.block_id, status="ok"))
    db.flush()
    return sec1, sec2, tracks, blocks


def seed_routes(db, sec1, sec2):
    # Two routes on the double-line section (each other's alternate) + one single-line.
    r1 = Route(corridor_type=CorridorType.double_line)
    r2 = Route(corridor_type=CorridorType.double_line)
    r3 = Route(corridor_type=CorridorType.single_line)
    db.add_all([r1, r2, r3])
    db.flush()
    db.add(AlternateRoute(route_id=r1.route_id, alternate_route_id=r2.route_id))
    db.add(AlternateRoute(route_id=r2.route_id, alternate_route_id=r1.route_id))
    db.flush()

    # Geographic link (many-to-many): which sections each route traverses. This is
    # what lets the traffic engine scope "affected trains" by LOCATION — a block is
    # only disruptive to trains whose route actually passes through its section.
    # r1/r2 run the double-line Section A; r3 runs the single-line Section B.
    db.add_all([
        RouteSection(route_id=r1.route_id, section_id=sec1.section_id, seq=1),
        RouteSection(route_id=r2.route_id, section_id=sec1.section_id, seq=1),
        RouteSection(route_id=r3.route_id, section_id=sec2.section_id, seq=1),
    ])
    db.flush()
    return [r1, r2, r3]


def seed_trains(db, routes):
    trains = []
    for i in range(8):
        cat = TrainCategory.passenger if i % 3 else TrainCategory.goods
        t = Train(train_category=cat, type=("express" if cat == TrainCategory.passenger else "freight"),
                  priority=random.randint(1, 5))
        trains.append(t)
    db.add_all(trains)
    db.flush()

    for t in trains:
        for d in range(7):  # one run per day for a week
            route = random.choice(routes)
            dep = NOW + timedelta(days=d, hours=random.randint(5, 20))
            db.add(TrainSchedule(
                train_id=t.train_id,
                route_id=route.route_id,
                planned_departure=dep,
                planned_arrival=dep + timedelta(hours=2),
            ))
    db.flush()
    return trains


def seed_compatibility_matrix(db):
    """HAND-SEEDED — encodes a safety claim. ASSUMPTION: validate with a domain
    mentor. conditions = how combined_duration is derived (parallel vs sequential)."""
    rows = [
        ("track", "signal", True, "parallel: compatible if not on the same physical asset"),
        ("track", "traction", True, "sequential: only with confirmed traction de-energization"),
        ("signal", "traction", True, "parallel: generally compatible"),
        ("track", "track", False, "same discipline on same asset — do not co-schedule"),
        ("signal", "signal", False, "same discipline on same asset — do not co-schedule"),
        ("traction", "traction", False, "same discipline on same asset — do not co-schedule"),
    ]
    for a, b, ok, cond in rows:
        db.add(CompatibilityMatrix(task_type_a=a, task_type_b=b, compatible=ok, conditions=cond))
    db.flush()


def seed_resources(db):
    for _ in range(4):
        db.add(Resource(type=ResourceType.crew,
                        availability=[{"start": NOW.isoformat(),
                                       "end": (NOW + timedelta(days=7)).isoformat()}]))
    for _ in range(3):
        db.add(Resource(type=ResourceType.equipment,
                        availability=[{"start": NOW.isoformat(),
                                       "end": (NOW + timedelta(days=7)).isoformat()}]))
    db.flush()


# Named-system → asset-type mapping (Master Plan §12).
_SOURCE_ASSET = {
    SourceSystem.TMS: "track",
    SourceSystem.SMMS: "signal",
    SourceSystem.TDMS: "traction",
}


def seed_maintenance(db, sections, blocks):
    tasks = []
    sources = list(_SOURCE_ASSET.keys())
    for i in range(24):
        source = sources[i % 3]                    # ~1/3 each across TMS/SMMS/TDMS
        asset_type = _SOURCE_ASSET[source]
        section = sections[i % len(sections)]
        block = random.choice(blocks)
        overdue = random.randint(0, 60)
        safety_flagged = random.random() < 0.15     # ~15% safety-flagged
        cls = random.choice(["high", "medium", "low"])
        safety = {"safety_flagged": safety_flagged, "class": "safety_flagged" if safety_flagged else cls}

        task = MaintenanceTask(
            source_system=source,
            asset_type=asset_type,
            section_id=section.section_id,
            block_id=block.block_id,
            submitted_priority=random.randint(1, 5),
            estimated_duration=random.choice([30, 60, 90, 120, 180, 240]),
            overdue_days=overdue,
            required_resources={"crew": 1, "equipment": random.randint(0, 1)},
            preferred_window={"start": (NOW + timedelta(hours=6)).isoformat(),
                              "end": (NOW + timedelta(days=3)).isoformat()},
            dependencies=[],
            safety_constraints=safety,
            compatibility_group=asset_type,
            status="pending",
        )
        # Compute + persist the criticality score up front so /maintenance/ranked works.
        score, breakdown = score_task(safety_constraints=safety, overdue_days=overdue,
                                      trains_per_day=random.randint(2, 24))
        task.computed_criticality_score = score
        task.criticality_breakdown = breakdown
        tasks.append(task)
    db.add_all(tasks)
    db.flush()
    return tasks


def seed_reroute_demo(db, sec1, tracks, routes, trains):
    """Deterministic double-line REROUTE scenario (Test Plan §2.42).

    The random scatter in seed_trains tends to keep BOTH parallel lines busy, so
    no seeded block ever finds a genuinely free alternate and every double-line
    recommendation falls back to reschedule. Here we carve out one guaranteed
    reroute: a Section A block in a window NO random train can occupy (randoms
    depart hours 5-20; this is the day+1 00:00-03:00 slot), with a single train on
    route r1 and its alternate r2 left provably train-free -> engine recommends
    REROUTE r1 onto r2. Additive only: it does not touch the random scatter, so
    the single-line (§9.4) and reschedule-fallback (§2.43) scenarios still hold.
    """
    r1 = routes[0]                      # double-line; its alternate is routes[1] (r2)
    track_a = tracks[0]                 # a Section A (double-line) track
    start = NOW + timedelta(days=1)     # day+1 00:00 — outside the hours 5-20 scatter
    end = start + timedelta(hours=3)

    blk = Block(track_id=track_a.track_id, start_time=start, end_time=end,
                availability_status="available")
    db.add(blk)
    db.flush()
    db.add(SignalAsset(block_id=blk.block_id, status="ok"))
    db.add(TractionAsset(block_id=blk.block_id, status="ok"))

    # One train on r1 overlaps the window -> r1 affected; r2 stays free -> reroute.
    db.add(TrainSchedule(
        train_id=trains[0].train_id, route_id=r1.route_id,
        planned_departure=start + timedelta(minutes=30),
        planned_arrival=start + timedelta(hours=2, minutes=30),
    ))

    # A maintenance task on the block so the traffic router treats it as a candidate.
    task = MaintenanceTask(
        source_system=SourceSystem.TMS, asset_type="track",
        section_id=sec1.section_id, block_id=blk.block_id,
        submitted_priority=3, estimated_duration=120, overdue_days=10,
        required_resources={"crew": 1, "equipment": 0},
        preferred_window={"start": start.isoformat(), "end": end.isoformat()},
        dependencies=[], safety_constraints={"safety_flagged": False, "class": "medium"},
        compatibility_group="track", status="pending",
    )
    score, breakdown = score_task(safety_constraints=task.safety_constraints,
                                  overdue_days=10, trains_per_day=6)
    task.computed_criticality_score = score
    task.criticality_breakdown = breakdown
    db.add(task)
    db.flush()
    return blk


def main():
    db = SessionLocal()
    try:
        _reset(db)
        seed_users(db)
        sec1, sec2, tracks, blocks = seed_network(db)
        routes = seed_routes(db, sec1, sec2)
        trains = seed_trains(db, routes)
        seed_compatibility_matrix(db)
        seed_resources(db)
        tasks = seed_maintenance(db, [sec1, sec2], blocks)
        seed_reroute_demo(db, sec1, tracks, routes, trains)
        db.commit()
        print(f"Seeded: 2 sections, {len(tracks)} tracks, {len(blocks) + 1} blocks, "
              f"{len(tasks) + 1} maintenance tasks, 8 trains, 5 users "
              f"(incl. 1 deterministic double-line reroute scenario).")
        print("Login (demo): planner1 / Demo@12345 | approver1 has MFA (secret JBSWY3DPEHPK3PXP)")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
