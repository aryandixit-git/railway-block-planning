"""
Synthetic data generator (Phase 2, step 3 — Member 1).

Creates a small, realistic, clearly-SYNTHETIC dataset:
  - 6 sections (4 double-line, 2 single-line) over 10 physical tracks
  - one PERMITTED POSSESSION WINDOW per track per night (a `Block` row). These
    block rows are the ONLY thing that tells the CP-SAT solver when maintenance
    may be taken: optimization/scheduler.py reads Block.start_time/end_time for
    rows whose availability_status == "available" and constrains every task's
    start into that domain. So corridor contention is a property of THIS FILE —
    widen MAINT_WINDOW_HOURS and the solver schedules more work with no code
    change. That separation is deliberate: no maintenance policy in the solver.
  - a 30-day maintenance backlog spread across TMS / SMMS / TDMS (~1/3 each),
    each task's preferred_window anchored on the night its block sits in, so a
    weekly horizon naturally sees ~1/4 of the backlog
  - 40 trains with a month of schedules (bimodal day peaks, sparse at night)
  - hand-seeded compatibility_matrix (a SAFETY claim — never randomized)
  - resources, routes, alternate routes
  - seed users for each role (with one MFA-enabled approver)

Run:  python -m data.generate_synthetic_data      (from the repo root)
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

# --------------------------------------------------------------------------- #
# Dataset dimensions — the contention knobs.
#
# Occupancy, not row count, is what makes the optimizer's job real. With
#   capacity = tracks x window_minutes x nights
# and a 48h lock eating the first two nights, the weekly numbers below are:
#   10 tracks x 360 min x 5 usable nights = 18 000 possession-minutes
#   ~120 weekly-eligible tasks x ~120 min = ~14 400 task-minutes  -> ~80%
# i.e. the solver must genuinely triage, but can still prove OPTIMality fast.
# Past ~90% the 30s cap starts to bind and the objective stops being
# reproducible run-to-run, so raise these deliberately, not by accident.
# --------------------------------------------------------------------------- #
MAINT_WINDOW_HOURS = (0, 6)   # nightly possession window, local: 00:00-06:00
BACKLOG_DAYS = 30             # nights of blocks == span of the task backlog
N_TASKS = 500
N_TRAINS = 40
N_CREW = 12
N_EQUIPMENT = 6
UNAVAILABLE_BLOCK_EVERY = 37  # ~3% of blocks are withdrawn (exercises the filter)

# 6 sections -> 10 tracks. (name, corridor_type, n_tracks, WGS84 LINESTRING)
SECTION_SPEC = [
    ("Section A (double-line)", CorridorType.double_line, 2,
     "SRID=4326;LINESTRING(77.42 28.67, 77.70 28.30, 78.08 27.88)"),
    ("Section B (single-line)", CorridorType.single_line, 1,
     "SRID=4326;LINESTRING(77.76 22.61, 77.58 22.94, 77.40 23.26)"),
    ("Section C (double-line)", CorridorType.double_line, 2,
     "SRID=4326;LINESTRING(78.08 27.88, 78.40 27.55, 78.78 27.19)"),
    ("Section D (double-line)", CorridorType.double_line, 2,
     "SRID=4326;LINESTRING(73.86 18.52, 73.66 18.75, 73.41 19.02)"),
    ("Section E (single-line)", CorridorType.single_line, 1,
     "SRID=4326;LINESTRING(80.27 13.08, 80.02 13.35, 79.78 13.62)"),
    ("Section F (double-line)", CorridorType.double_line, 2,
     "SRID=4326;LINESTRING(88.36 22.57, 88.20 22.85, 88.04 23.14)"),
]

NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
# Night 0 = tonight's midnight. Every permitted window is DAY0 + n days.
DAY0 = NOW.replace(hour=0)


def _night(n: int):
    """(start, end) of the permitted possession window on night `n`."""
    w0, w1 = MAINT_WINDOW_HOURS
    return DAY0 + timedelta(days=n, hours=w0), DAY0 + timedelta(days=n, hours=w1)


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
    """Sections -> tracks -> one nightly possession window per track.

    The Block rows written here ARE the solver's time domain: it will only
    place a task inside a window whose availability_status == "available".
    Nothing in optimization/ decides when maintenance may happen.
    """
    sections, tracks = [], []
    for name, ctype, n_tracks, geom in SECTION_SPEC:
        s = RailwaySection(name=name, geometry=geom)
        db.add(s)
        db.flush()
        sections.append(s)
        for line_no in range(1, n_tracks + 1):
            tr = Track(section_id=s.section_id, line_number=line_no, status="operational")
            db.add(tr)
            tracks.append(tr)
    db.flush()

    blocks = []
    for tr in tracks:
        for n in range(BACKLOG_DAYS):
            start, end = _night(n)
            # A few windows are withdrawn (engineering allowance cancelled) so
            # the solver's availability filter is exercised, not assumed.
            withdrawn = (len(blocks) + 1) % UNAVAILABLE_BLOCK_EVERY == 0
            b = Block(
                track_id=tr.track_id,
                start_time=start,
                end_time=end,
                availability_status="withdrawn" if withdrawn else "available",
            )
            db.add(b)
            blocks.append(b)
    db.flush()

    # One signal + one traction asset per window — the SMMS/TDMS side of the
    # named-system mapping (Master Plan §12).
    for b in blocks:
        db.add(SignalAsset(block_id=b.block_id, status="ok"))
        db.add(TractionAsset(block_id=b.block_id, status="ok"))
    db.flush()
    return sections, tracks, blocks


def seed_routes(db, sections):
    """One route per running line. A double-line section's two routes are
    registered as each other's AlternateRoute, which is what makes a genuine
    REROUTE recommendation possible; single-line sections get one route and can
    therefore only ever be rescheduled.
    """
    routes, pairs = [], []
    for (_, ctype, n_tracks, _), s in zip(SECTION_SPEC, sections):
        on_section = []
        for _ in range(n_tracks):
            r = Route(corridor_type=ctype)
            db.add(r)
            db.flush()
            db.add(RouteSection(route_id=r.route_id, section_id=s.section_id, seq=1))
            on_section.append(r)
            routes.append(r)
        if len(on_section) == 2:
            up, down = on_section
            db.add(AlternateRoute(route_id=up.route_id, alternate_route_id=down.route_id))
            db.add(AlternateRoute(route_id=down.route_id, alternate_route_id=up.route_id))
            pairs.append((up, down))
    # One long-distance path over the two geographically contiguous northern
    # sections (A ends where C begins) so route_sections is genuinely many-to-many.
    long_haul = Route(corridor_type=CorridorType.double_line)
    db.add(long_haul)
    db.flush()
    db.add(RouteSection(route_id=long_haul.route_id, section_id=sections[0].section_id, seq=1))
    db.add(RouteSection(route_id=long_haul.route_id, section_id=sections[2].section_id, seq=2))
    routes.append(long_haul)
    db.flush()
    return routes, pairs


# Departures per hour of day (relative weights). Bimodal 07-10 / 17-20 peaks with
# a thin 04-06 first-services ramp, ~10% of traffic between 00:00 and 06:00. This
# is what makes the nightly possession window a real trough rather than an
# assumption, and it leaves enough night traffic that a possession costs
# measurable delay in the simulation.
HOUR_WEIGHTS = [2, 1, 1, 2, 5, 7, 9, 14, 16, 13, 8, 6, 5, 5, 6, 7, 9, 15, 16, 12, 7, 5, 3, 2]


def seed_trains(db, routes, pairs):
    """N_TRAINS scheduled services: each keeps a FIXED route and nominal
    departure time and repeats daily, so the peak hour is a property of the
    timetable rather than of the RNG.

    The timetable starts on DAY 1 — night 0 is deliberately left traffic-free
    for the deterministic reroute scenario in seed_reroute_demo.
    """
    hours = list(range(24))
    trains, timetable = [], []
    for i in range(N_TRAINS):
        cat = TrainCategory.passenger if i % 3 else TrainCategory.goods
        trains.append(Train(
            train_category=cat,
            type="express" if cat is TrainCategory.passenger else "freight",
            priority=random.randint(1, 5),
        ))
        timetable.append([
            random.choice(routes),
            random.choices(hours, weights=HOUR_WEIGHTS, k=1)[0],
            random.randrange(0, 60, 5),
            random.choice([90, 120, 150, 180, 240]),   # journey minutes
        ])

    # Pin a few night goods paths onto the double-line sections so the traffic
    # engine always has real night conflicts to resolve: one line of each pair
    # gets a nightly path (reroute possible), and both lines of pairs[0]/pairs[1]
    # do (no free alternate -> reschedule fallback, Test Plan §2.43).
    night_paths = [(up, 1 + i) for i, (up, _) in enumerate(pairs)]
    night_paths += [(down, 2 + i) for i, (_, down) in enumerate(pairs[:2])]
    for slot, (route, hour) in enumerate(night_paths[:N_TRAINS]):
        timetable[slot][0] = route
        timetable[slot][1] = hour

    db.add_all(trains)
    db.flush()
    for t, (route, hh, mm, journey) in zip(trains, timetable):
        for d in range(1, BACKLOG_DAYS):
            dep = DAY0 + timedelta(days=d, hours=hh, minutes=mm + random.randint(-4, 4))
            db.add(TrainSchedule(
                train_id=t.train_id,
                route_id=route.route_id,
                planned_departure=dep,
                planned_arrival=dep + timedelta(minutes=journey),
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
    """N_CREW gangs and N_EQUIPMENT machines, available across the whole backlog.

    The optimizer currently reads only the COUNT of each type (as the capacity of
    its cumulative constraint), not these availability intervals — they are
    seeded so the shape is right for a later per-window capacity model.
    """
    horizon = [{"start": DAY0.isoformat(),
                "end": (DAY0 + timedelta(days=BACKLOG_DAYS)).isoformat()}]
    for _ in range(N_CREW):
        db.add(Resource(type=ResourceType.crew, availability=horizon))
    for _ in range(N_EQUIPMENT):
        db.add(Resource(type=ResourceType.equipment, availability=horizon))
    db.flush()


# Named-system → asset-type mapping (Master Plan §12).
_SOURCE_ASSET = {
    SourceSystem.TMS: "track",
    SourceSystem.SMMS: "signal",
    SourceSystem.TDMS: "traction",
}


def seed_maintenance(db, tracks, blocks):
    """A BACKLOG_DAYS-long backlog of N_TASKS jobs. Two properties matter:

    1. section_id is DERIVED FROM THE BLOCK (block -> track -> section), never
       drawn independently. Drawing the two separately is what previously let a
       task claim Section A while physically sitting on a Section B track, so a
       section-scoped solve leaked foreign tracks into the plan.
    2. preferred_window is anchored on the night its block sits in. That makes a
       weekly solve see roughly BACKLOG_DAYS/7 of the backlog, and it makes two
       tasks that share a block also share a window — which is the precondition
       bundling.py checks before it will consider co-scheduling them.
    """
    section_of_track = {tr.track_id: tr.section_id for tr in tracks}
    by_track = {}
    for b in blocks:
        by_track.setdefault(b.track_id, []).append(b)
    track_ids = sorted(by_track)

    tasks = []
    sources = list(_SOURCE_ASSET.keys())
    for i in range(N_TASKS):
        source = sources[i % 3]                    # ~1/3 each across TMS/SMMS/TDMS
        asset_type = _SOURCE_ASSET[source]
        # Round-robin the tracks so no track is starved, random night within it.
        track_id = track_ids[i % len(track_ids)]
        block = random.choice(by_track[track_id])

        # ~12% severely overdue (>= SEVERE_OVERDUE_DAYS) and ~12% safety-flagged;
        # both make a task FORCED, i.e. the solver may not drop it (H2).
        if random.random() < 0.12:
            overdue = random.randint(45, 120)
        else:
            overdue = random.randint(0, 40)
        safety_flagged = random.random() < 0.12
        cls = random.choice(["high", "medium", "low"])
        safety = {"safety_flagged": safety_flagged,
                  "class": "safety_flagged" if safety_flagged else cls}

        window_days = random.randint(2, 5)
        task = MaintenanceTask(
            source_system=source,
            asset_type=asset_type,
            section_id=section_of_track[block.track_id],
            block_id=block.block_id,
            submitted_priority=random.randint(1, 5),
            estimated_duration=random.choice([30, 60, 90, 120, 180, 240]),
            overdue_days=overdue,
            required_resources={"crew": 1, "equipment": random.randint(0, 1)},
            preferred_window={
                "start": block.start_time.isoformat(),
                "end": (block.start_time + timedelta(days=window_days)).isoformat(),
            },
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


def seed_reroute_demo(db, section_a, tracks, pair, trains, blocks):
    """Deterministic double-line REROUTE scenario (Test Plan §2.42).

    Night 0 carries no timetabled traffic (seed_trains starts on day 1), so we
    put exactly one train on the up line inside that night's possession window
    and leave the down line provably train-free -> the engine must recommend
    REROUTE rather than reschedule. Nights 1+ have paths on BOTH lines of this
    section, which keeps the reschedule-fallback case (§2.43) alive too.

    Unlike the earlier version this reuses the night-0 window seeded above
    instead of inventing an off-window block — the permitted windows must all
    come from one place or the solver's domain stops meaning anything.
    """
    r_up, _r_down = pair
    track_a = tracks[0]                       # Section A, line 1
    night0_start = _night(0)[0]
    blk = next(b for b in blocks
               if b.track_id == track_a.track_id
               and b.start_time == night0_start
               and b.availability_status == "available")

    db.add(TrainSchedule(
        train_id=trains[0].train_id, route_id=r_up.route_id,
        planned_departure=blk.start_time + timedelta(minutes=30),
        planned_arrival=blk.start_time + timedelta(hours=2, minutes=30),
    ))

    # A maintenance task on the block so the traffic router treats it as a candidate.
    task = MaintenanceTask(
        source_system=SourceSystem.TMS, asset_type="track",
        section_id=section_a.section_id, block_id=blk.block_id,
        submitted_priority=3, estimated_duration=120, overdue_days=10,
        required_resources={"crew": 1, "equipment": 0},
        preferred_window={"start": blk.start_time.isoformat(),
                          "end": blk.end_time.isoformat()},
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


def _report(tracks, blocks, tasks):
    """Print the contention arithmetic, because that — not row count — is what
    decides whether the optimizer has a real problem to solve."""
    w0, w1 = MAINT_WINDOW_HOURS
    window_min = (w1 - w0) * 60
    available = sum(1 for b in blocks if b.availability_status == "available")
    week_end = DAY0 + timedelta(days=7)
    eligible = [t for t in tasks
                if datetime.fromisoformat(t.preferred_window["start"]) < week_end]
    demand = sum(t.estimated_duration for t in eligible)
    # A 48h lock (the UI default) removes the first two nights from the usable set.
    capacity = len(tracks) * window_min * 5
    print(f"Seeded: {len(SECTION_SPEC)} sections, {len(tracks)} tracks, "
          f"{len(blocks)} nightly windows ({available} available), "
          f"{len(tasks)} maintenance tasks, {N_TRAINS} trains, 5 users "
          f"(incl. 1 deterministic double-line reroute scenario).")
    print(f"Possession window: {w0:02d}:00-{w1:02d}:00 ({window_min} min/night) "
          f"over {BACKLOG_DAYS} nights.")
    print(f"Weekly contention: {len(eligible)} eligible tasks need {demand} min "
          f"against {capacity} min of possession (5 usable nights after a 48h lock) "
          f"-> {demand / capacity * 100:.0f}% occupancy.")
    print("Widen MAINT_WINDOW_HOURS to schedule more work — the solver holds no "
          "window policy, it reads these blocks.")


def main():
    db = SessionLocal()
    try:
        _reset(db)
        seed_users(db)
        sections, tracks, blocks = seed_network(db)
        routes, pairs = seed_routes(db, sections)
        trains = seed_trains(db, routes, pairs)
        seed_compatibility_matrix(db)
        seed_resources(db)
        tasks = seed_maintenance(db, tracks, blocks)
        seed_reroute_demo(db, sections[0], tracks, pairs[0], trains, blocks)
        db.commit()
        _report(tracks, blocks, tasks)
        print("Login (demo): planner1 / Demo@12345 | approver1 has MFA (secret JBSWY3DPEHPK3PXP)")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
