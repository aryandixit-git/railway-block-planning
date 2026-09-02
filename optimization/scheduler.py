"""
OR-Tools CP-SAT scheduling engine — Member 2 (AI/ML & Optimization), Phase 6.

Replaces the stub. Jointly schedules Track/Signal/Traction maintenance over one
shared block-window resource pool (Master Plan §5), so the three disciplines
compete for the same track time instead of running as three siloed schedulers.

Frozen contract (Member 1's async wiring in app/jobs.py depends on it):
    solve(request: dict, db) -> {"plan_id": int, "metrics": dict, "solver_version": str}

Design split:
  * build_and_solve(problem, ...)  — a PURE CP-SAT model over plain dicts, no DB,
    no app imports. This is what the Phase-8 constraint-safety tests drive.
  * solve(request, db)             — the DB adapter: pulls tasks/blocks/resources/
    traffic from the ORM, builds `problem`, calls build_and_solve, persists a Plan.

Hard constraints (never optimized away — each has a test in test_member2.py):
  H1  No two maintenance jobs overlap on the same physical track (AddNoOverlap),
      unless they are a compatible bundle sharing one window.
  H2  Safety-flagged / severely-overdue tasks MUST be scheduled within the horizon.
  H3  Crew and equipment are never double-booked (AddCumulative per resource).
  H4  Bundling only within the compatibility matrix (candidate bundles are
      pre-filtered by bundling.py; the solver only ever merges compatible tasks).

Objective (weighted sum, priority order — §5). Maximized:
  T1 (weight W_BACKLOG) schedule high-criticality work  -> minimize overdue/safety backlog
  T2 (weight W_DELAY)   keep work out of the peak traffic window -> minimize train delay
  T3 (weight W_BUNDLE)  reward using a compatible bundle (fewer, shared windows)
"""
import time
from typing import Any, Dict, List, Optional

from ortools.sat.python import cp_model

# ---- Weight constants (priority order; T1 >> T2 >> T3). Documented per §5. ---
W_BACKLOG = 1000      # schedule a criticality point of work — dominates everything
W_DELAY = 40          # cost of one train disrupted by peak-window maintenance
W_BUNDLE = 25         # reward per compatible bundle actually used
SEVERE_OVERDUE_DAYS = 45   # at/above this a task is force-scheduled (hard H2)


def _add_reified_lt(model, var, const, b):
    """b <=> (var < const)."""
    model.Add(var < const).OnlyEnforceIf(b)
    model.Add(var >= const).OnlyEnforceIf(b.Not())


def _add_reified_gt(model, var, const, b):
    """b <=> (var > const)."""
    model.Add(var > const).OnlyEnforceIf(b)
    model.Add(var <= const).OnlyEnforceIf(b.Not())


def build_and_solve(
    problem: Dict[str, Any],
    *,
    max_seconds: int = 30,
    warm_start: Optional[Dict[int, int]] = None,
    workers: int = 8,
) -> Dict[str, Any]:
    """Pure CP-SAT solve over plain dicts. See module docstring for `problem` shape:

    problem = {
      horizon_minutes: int,
      crew_capacity: int, equipment_capacity: int,
      peak_start_min: int, peak_end_min: int, peak_trains: int,
      tasks: [{task_id, track_id, duration, forced(bool), score(int),
               crew(int), equipment(int)}],
      bundles: [{bundle_id, task_ids:[...], combined_duration, mode}],  # same-track only
    }
    """
    H = int(problem["horizon_minutes"])
    tasks = problem["tasks"]
    bundles = problem.get("bundles", [])
    peak_start = int(problem.get("peak_start_min", 0))
    peak_end = int(problem.get("peak_end_min", 0))
    peak_trains = int(problem.get("peak_trains", 0))
    has_peak = peak_end > peak_start and peak_trains > 0

    model = cp_model.CpModel()
    by_id = {t["task_id"]: t for t in tasks}

    present, start, end = {}, {}, {}
    res_iv = {}          # resource-demand interval (present-based)
    for t in tasks:
        tid, d = t["task_id"], int(t["duration"])
        d = min(d, H)                                   # never longer than the horizon
        present[tid] = model.NewBoolVar(f"present_{tid}")
        if t.get("forced"):
            model.Add(present[tid] == 1)                # H2: safety/overdue force-scheduled
        start[tid] = model.NewIntVar(0, max(0, H - d), f"start_{tid}")
        end[tid] = model.NewIntVar(0, H, f"end_{tid}")
        model.Add(end[tid] == start[tid] + d)
        res_iv[tid] = model.NewOptionalIntervalVar(start[tid], d, end[tid], present[tid], f"res_{tid}")

    # ---- Bundles (H4: candidates are already compatibility-checked) ----------
    use = {}
    members_of = {}                      # task_id -> [bundle_id, ...]
    valid_bundles = []
    for b in bundles:
        tids = [tid for tid in b["task_ids"] if tid in by_id]
        if len(tids) < 2:
            continue
        # A bundle must sit on ONE physical track to share a single window.
        if len({by_id[tid]["track_id"] for tid in tids}) != 1:
            continue
        bid = b["bundle_id"]
        use[bid] = model.NewBoolVar(f"use_bundle_{bid}")
        valid_bundles.append({**b, "task_ids": tids})
        anchor = tids[0]
        for tid in tids:
            members_of.setdefault(tid, []).append(bid)
            model.Add(present[tid] == 1).OnlyEnforceIf(use[bid])       # bundled => present
            if tid != anchor:
                model.Add(start[tid] == start[anchor]).OnlyEnforceIf(use[bid])  # co-start

    # Each task in at most one *used* bundle; bundled_i = OR of its bundle uses.
    bundled = {}
    for t in tasks:
        tid = t["task_id"]
        bids = members_of.get(tid, [])
        bundled[tid] = model.NewBoolVar(f"bundled_{tid}")
        if bids:
            model.Add(sum(use[bid] for bid in bids) <= 1)
            model.Add(bundled[tid] == sum(use[bid] for bid in bids))
        else:
            model.Add(bundled[tid] == 0)

    # ---- H1: no-overlap per physical track ----------------------------------
    tracks: Dict[Any, List] = {}
    for t in tasks:
        tid, d = t["task_id"], min(int(t["duration"]), H)
        occ_present = model.NewBoolVar(f"occ_present_{tid}")          # present AND not bundled
        model.Add(occ_present <= present[tid])
        model.Add(occ_present + bundled[tid] <= 1)
        model.Add(occ_present >= present[tid] - bundled[tid])
        occ_iv = model.NewOptionalIntervalVar(start[tid], d, end[tid], occ_present, f"occ_{tid}")
        tracks.setdefault(t["track_id"], []).append(occ_iv)

    for b in valid_bundles:               # one merged window per used bundle
        anchor = b["task_ids"][0]
        cd = min(int(b["combined_duration"]), H)
        b_end = model.NewIntVar(0, H, f"bend_{b['bundle_id']}")
        model.Add(b_end == start[anchor] + cd)
        occ_b = model.NewOptionalIntervalVar(start[anchor], cd, b_end, use[b["bundle_id"]],
                                             f"occ_bundle_{b['bundle_id']}")
        tracks[by_id[anchor]["track_id"]].append(occ_b)

    for track_id, intervals in tracks.items():
        model.AddNoOverlap(intervals)

    # ---- H3: resource capacity (crew, equipment) never double-booked --------
    crew_cap = int(problem.get("crew_capacity", 1))
    equip_cap = int(problem.get("equipment_capacity", 1))
    crew_demands = [int(by_id[t]["crew"]) for t in by_id]
    equip_demands = [int(by_id[t]["equipment"]) for t in by_id]
    if any(crew_demands):
        model.AddCumulative([res_iv[t] for t in by_id], crew_demands, max(crew_cap, max(crew_demands)))
    if any(equip_demands):
        model.AddCumulative([res_iv[t] for t in by_id], equip_demands, max(equip_cap, max(equip_demands)))

    # ---- Objective terms -----------------------------------------------------
    obj = []
    # T1: schedule high-criticality work (dominant).
    for t in tasks:
        obj.append(W_BACKLOG * int(round(t["score"])) * present[t["task_id"]])

    # T2: penalise maintenance that sits inside the peak traffic window.
    in_peak = {}
    if has_peak:
        for t in tasks:
            tid = t["task_id"]
            b_lt = model.NewBoolVar(f"startlt_{tid}")     # start < peak_end
            b_gt = model.NewBoolVar(f"endgt_{tid}")       # end   > peak_start
            _add_reified_lt(model, start[tid], peak_end, b_lt)
            _add_reified_gt(model, end[tid], peak_start, b_gt)
            olap = model.NewBoolVar(f"peakolap_{tid}")
            model.AddBoolAnd([b_lt, b_gt]).OnlyEnforceIf(olap)
            model.AddBoolOr([b_lt.Not(), b_gt.Not()]).OnlyEnforceIf(olap.Not())
            pp = model.NewBoolVar(f"present_peak_{tid}")  # present AND in peak
            model.AddBoolAnd([present[tid], olap]).OnlyEnforceIf(pp)
            model.AddBoolOr([present[tid].Not(), olap.Not()]).OnlyEnforceIf(pp.Not())
            in_peak[tid] = pp
            obj.append(-W_DELAY * peak_trains * pp)

    # T3: reward compatible bundles actually used.
    for b in valid_bundles:
        obj.append(W_BUNDLE * use[b["bundle_id"]])

    model.Maximize(sum(obj))

    # ---- Warm start (incremental re-optimization) ---------------------------
    if warm_start:
        for tid, s in warm_start.items():
            if tid in start:
                model.AddHint(present[tid], 1)
                model.AddHint(start[tid], max(0, min(int(s), H - min(int(by_id[tid]["duration"]), H))))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(max_seconds)   # never hangs a demo
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = 26027
    if warm_start:
        # The prior plan is only a PARTIAL hint after a new event arrives (the
        # disturbance can make the old starts infeasible). Repair the hint to a
        # feasible point before search, otherwise CP-SAT burns extra branches
        # reconciling a stale hint mid-search and the incremental re-solve ends
        # up doing MORE work than a cold rebuild on some OR-Tools platform builds.
        solver.parameters.repair_hint = True
    t0 = time.perf_counter()
    status = solver.Solve(model)
    wall = time.perf_counter() - t0

    feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    schedule, present_ids, bundles_used = [], [], []
    if feasible:
        used_anchor = {}
        for b in valid_bundles:
            if solver.Value(use[b["bundle_id"]]):
                bundles_used.append(b["bundle_id"])
                for tid in b["task_ids"]:
                    used_anchor[tid] = b["bundle_id"]
        for t in tasks:
            tid = t["task_id"]
            if solver.Value(present[tid]):
                present_ids.append(tid)
                schedule.append({
                    "task_id": tid, "track_id": t["track_id"],
                    "start_min": solver.Value(start[tid]), "end_min": solver.Value(end[tid]),
                    "in_bundle": tid in used_anchor, "bundle_id": used_anchor.get(tid),
                    "in_peak": bool(solver.Value(in_peak[tid])) if tid in in_peak else False,
                })
    unscheduled = [t["task_id"] for t in tasks if t["task_id"] not in present_ids]
    return {
        "status": solver.StatusName(status),
        "feasible": feasible,
        "objective": solver.ObjectiveValue() if feasible else None,
        # track_id is int for real block-tracks but a "free-N" string for tasks
        # with no block, so coerce to str in the sort key — a mixed int/str tuple
        # raises TypeError when two slots share a start_min (CP-SAT picks the
        # solution nondeterministically, so it only bites on some runs).
        "schedule": sorted(schedule, key=lambda x: (x["start_min"], str(x["track_id"]))),
        "present_task_ids": present_ids,
        "unscheduled_task_ids": unscheduled,
        "bundles_used": bundles_used,
        "solve_time_sec": round(solver.WallTime(), 3),
        "wall_time_sec": round(wall, 3),
        "num_branches": solver.NumBranches(),
        "num_conflicts": solver.NumConflicts(),
    }


# =========================================================================== #
# DB adapter — pulls the ORM into `problem`, persists a Plan. Lazy app imports.
# =========================================================================== #
_HORIZON_DAYS = {"weekly": 7, "monthly": 30}


def _ortools_version() -> str:
    try:
        import ortools
        return getattr(ortools, "__version__", "unknown")
    except Exception:  # noqa: BLE001
        return "unknown"


def _floor_hour(dt):
    return dt.replace(minute=0, second=0, microsecond=0)


def _to_min(dt, origin) -> int:
    return int((dt - origin).total_seconds() // 60)


def _compute_peak(schedules, origin, horizon_min):
    """Busiest 1-hour window across the corridor -> (peak_start, peak_end, peak_trains)."""
    counts: Dict[int, int] = {}
    for s in schedules:
        lo = max(0, _to_min(s["departure"], origin))
        hi = min(horizon_min, _to_min(s["arrival"], origin))
        h = (lo // 60) * 60
        while h < hi:
            counts[h] = counts.get(h, 0) + 1
            h += 60
    if not counts:
        return 0, 0, 0
    peak_start = max(counts, key=counts.get)
    return peak_start, peak_start + 60, counts[peak_start]


def solve(request: dict, db=None) -> dict:
    """Frozen entrypoint called by app.jobs.run_optimization_job."""
    from datetime import datetime, timedelta, timezone

    from app.config import settings
    from app.models import (Block, HorizonType, MaintenanceTask, OptimizationRun,
                            Plan, Resource, ResourceType, Track, TrainSchedule)
    from app.services.criticality_scoring import score_task

    from optimization.bundling import detect_bundles

    horizon = request.get("horizon_type", HorizonType.weekly.value)
    horizon = horizon.value if hasattr(horizon, "value") else str(horizon)
    horizon_days = _HORIZON_DAYS.get(horizon, 7)
    horizon_min = horizon_days * 24 * 60
    section_ids = request.get("section_ids")
    lock_first_hours = int(request.get("lock_first_hours", 48))
    event = request.get("event")                       # optional emergency possession (§6)
    warm_from = request.get("warm_start_from_run_id")  # optional prior run to warm-start from

    if db is None:      # allows a dry-run without persistence
        return {"plan_id": None, "solver_version": "ortools-cpsat", "metrics": {"feasible": False}}

    q = db.query(MaintenanceTask)
    if section_ids:
        q = q.filter(MaintenanceTask.section_id.in_(section_ids))
    task_rows = q.all()

    # Anchor minute-0 at the earliest relevant time so tasks & trains share a clock.
    sched_rows = db.query(TrainSchedule).all()
    anchors = [b.start_time for b in db.query(Block).all() if b.start_time] + \
              [s.planned_departure for s in sched_rows]
    origin = _floor_hour(min(anchors)) if anchors else _floor_hour(datetime.now(timezone.utc))

    block_track = {b.block_id: b.track_id for b in db.query(Block).all()}
    tasks, bundle_input = [], []
    for t in task_rows:
        track_id = block_track.get(t.block_id) or f"free-{t.task_id}"
        sc = t.safety_constraints or {}
        forced = bool(sc.get("safety_flagged")) or (t.overdue_days or 0) >= SEVERE_OVERDUE_DAYS
        score = t.computed_criticality_score
        if score is None:
            score, _ = score_task(safety_constraints=sc, overdue_days=t.overdue_days or 0)
        rr = t.required_resources or {}
        tasks.append({
            "task_id": t.task_id, "track_id": track_id, "duration": int(t.estimated_duration),
            "forced": forced, "score": float(score),
            "crew": int(rr.get("crew", 1)), "equipment": int(rr.get("equipment", 0)),
        })
        bundle_input.append({
            "task_id": t.task_id, "asset_type": t.asset_type,
            "compatibility_group": t.compatibility_group, "block_id": t.block_id,
            "section_id": t.section_id, "estimated_duration": int(t.estimated_duration),
            "preferred_window": t.preferred_window,
        })

    from app.models import CompatibilityMatrix
    matrix = [{"task_type_a": m.task_type_a, "task_type_b": m.task_type_b,
               "compatible": m.compatible, "conditions": m.conditions}
              for m in db.query(CompatibilityMatrix).all()]
    bundles = detect_bundles(bundle_input, matrix)

    schedules = [{"train_id": s.train_id, "route_id": s.route_id,
                  "departure": s.planned_departure, "arrival": s.planned_arrival}
                 for s in sched_rows]
    peak_start, peak_end, peak_trains = _compute_peak(schedules, origin, horizon_min)

    crew_cap = db.query(Resource).filter(Resource.type == ResourceType.crew).count() or 1
    equip_cap = db.query(Resource).filter(Resource.type == ResourceType.equipment).count() or 1

    # --- Event-triggered re-optimization (§6) --------------------------------
    # Optionally inject an emergency possession, then warm-start from a prior
    # plan so the solver only repairs what the event disturbed (build_and_solve's
    # warm_start, mirrored by resolve_incremental). Both are opt-in; with neither
    # set this stays a normal cold solve, so existing callers are unaffected.
    EMERGENCY_TASK_ID = -1
    emergency_meta = None
    if event:
        ev_section = int(event["section_id"])
        ev_duration = min(int(event.get("estimated_duration", 120)), horizon_min)
        ev_crew = int(event.get("crew", 1))
        # Land the emergency on a REAL numeric track of the affected section so it
        # contends with that section's planned work (and renders on the board —
        # the frontend drops rows whose track_id isn't numeric). Prefer the track
        # already carrying the most tasks (max contention); else the first track.
        sec_tracks = [tr.track_id for tr in db.query(Track).filter(Track.section_id == ev_section).all()]
        track_use: Dict[Any, int] = {}
        for t in tasks:
            if t["track_id"] in sec_tracks:
                track_use[t["track_id"]] = track_use.get(t["track_id"], 0) + 1
        if track_use:
            ev_track = max(track_use, key=track_use.get)
        elif sec_tracks:
            ev_track = sec_tracks[0]
        else:
            # Section has no tracks — fall back to any numeric track so the slot
            # still renders; the full-crew demand still forces global contention.
            numeric_tracks = [t["track_id"] for t in tasks if isinstance(t["track_id"], int)]
            ev_track = numeric_tracks[0] if numeric_tracks else 0
        top_score = max((t["score"] for t in tasks), default=100.0)
        tasks.append({
            "task_id": EMERGENCY_TASK_ID, "track_id": ev_track, "duration": ev_duration,
            "forced": True, "score": float(top_score) + 1.0,
            # Demand the whole crew pool for its window -> other crew work can't
            # overlap it, guaranteeing a visible reshuffle around the emergency.
            "crew": max(ev_crew, crew_cap), "equipment": 0,
        })
        emergency_meta = {
            "section_id": ev_section,
            "asset_type": event.get("asset_type") or "Emergency possession",
            "estimated_duration": ev_duration, "crew": ev_crew, "note": event.get("note"),
        }

    warm_start = None
    if warm_from:
        prev = db.get(OptimizationRun, int(warm_from))
        prev_sched = (prev.metrics or {}).get("schedule", []) if prev else []
        warm_start = {row["task_id"]: row["start_min"]
                      for row in prev_sched
                      if isinstance(row.get("task_id"), int) and isinstance(row.get("start_min"), int)}

    problem = {
        "horizon_minutes": horizon_min, "crew_capacity": crew_cap, "equipment_capacity": equip_cap,
        "peak_start_min": peak_start, "peak_end_min": peak_end, "peak_trains": peak_trains,
        "tasks": tasks, "bundles": bundles,
    }
    result = build_and_solve(problem, max_seconds=int(getattr(settings, "SOLVER_MAX_SECONDS", 30)),
                             warm_start=warm_start)

    # Turn solver minutes back into wall-clock ISO for the dashboard / sim, and
    # enrich each row with the display metadata the berth-board needs (asset
    # type / source system / forced). This lets GET /optimization/{run_id}
    # surface the full plan-task detail straight from run.metrics["schedule"] —
    # no separate plan-detail endpoint or mock adapter required.
    task_meta = {t.task_id: t for t in task_rows}
    forced_ids = {t["task_id"] for t in tasks if t["forced"]}
    for row in result["schedule"]:
        is_emergency = row["task_id"] == EMERGENCY_TASK_ID
        meta = task_meta.get(row["task_id"])
        row["block_id"] = meta.block_id if meta else None
        row["asset_type"] = (
            emergency_meta["asset_type"] if is_emergency and emergency_meta
            else (meta.asset_type if meta else None)
        )
        row["source_system"] = (
            meta.source_system.value if meta and meta.source_system is not None else None
        )
        row["forced"] = row["task_id"] in forced_ids
        row["emergency"] = is_emergency
        row["start_iso"] = (origin + timedelta(minutes=row["start_min"])).isoformat()
        row["end_iso"] = (origin + timedelta(minutes=row["end_min"])).isoformat()
    metrics = {
        "status": result["status"], "feasible": result["feasible"],
        "horizon_type": horizon, "horizon_days": horizon_days,
        "tasks_total": len(tasks), "tasks_scheduled": len(result["present_task_ids"]),
        "bundles_detected": len(bundles), "bundles_used": len(result["bundles_used"]),
        "safety_all_scheduled": forced_ids.issubset(set(result["present_task_ids"])),
        "unscheduled_task_ids": result["unscheduled_task_ids"],
        # The section filter this run was solved under (None = whole network).
        # simulation/corridor_sim.py replays it so the sim scopes to the same
        # sections the plan actually covers.
        "section_ids": section_ids,
        "peak_window": {"start_min": peak_start, "end_min": peak_end, "trains": peak_trains,
                        "start_iso": (origin + timedelta(minutes=peak_start)).isoformat() if peak_trains else None},
        "objective": result["objective"], "solve_time_sec": result["solve_time_sec"],
        # Warm-start / event-trigger telemetry (§6) — the "repaired fast" proof.
        "warm_started": bool(warm_start),
        "warm_start_from_run_id": int(warm_from) if warm_from else None,
        "event": emergency_meta,
        "emergency_task_id": EMERGENCY_TASK_ID if emergency_meta else None,
        "num_branches": result.get("num_branches"),
        "num_conflicts": result.get("num_conflicts"),
        "wall_time_sec": result.get("wall_time_sec"),
        "origin_iso": origin.isoformat(), "schedule": result["schedule"],
    }

    plan = Plan(
        horizon_type=horizon,
        generated_at=datetime.now(timezone.utc),
        locked_until=datetime.now(timezone.utc) + timedelta(hours=lock_first_hours),
        status="proposed",
    )
    db.add(plan)
    db.flush()
    # Surface the persisted plan_id inside metrics too: it is served verbatim by
    # GET /optimization/{run_id}, and the frontend uses metrics.plan_id to target
    # POST /simulation/run. Without it the UI falls back to run_id, which drifts
    # from plan_id (simulation runs advance run_id but create no Plan) -> 404.
    metrics["plan_id"] = plan.plan_id
    return {
        "plan_id": plan.plan_id,
        "solver_version": f"ortools-cpsat-{_ortools_version()}",
        "metrics": metrics,
    }


# --------------------------------------------------------------------------- #
# Convenience run modes + incremental re-optimization (Solo runbook Phase 6).
# --------------------------------------------------------------------------- #
def solve_weekly(db, section_ids=None, lock_first_hours: int = 48) -> dict:
    return solve({"horizon_type": "weekly", "section_ids": section_ids,
                  "lock_first_hours": lock_first_hours}, db=db)


def solve_monthly(db, section_ids=None) -> dict:
    return solve({"horizon_type": "monthly", "section_ids": section_ids,
                  "lock_first_hours": 0}, db=db)


def resolve_incremental(problem: Dict[str, Any], previous_schedule: List[Dict[str, Any]],
                        *, max_seconds: int = 30, workers: int = 8) -> dict:
    """Warm-started re-solve: hint the previous solution so the solver only
    repairs what the new event disturbed (Master Plan §6). Pure — mirrors
    build_and_solve so it's testable without a DB."""
    warm = {row["task_id"]: row["start_min"] for row in previous_schedule}
    return build_and_solve(problem, max_seconds=max_seconds, warm_start=warm, workers=workers)
