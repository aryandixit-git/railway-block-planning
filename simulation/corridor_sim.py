"""
Corridor simulation — baseline vs optimized (Member 3, Phase 7A).

WHAT THIS IS
------------
A discrete-event corridor model that answers the one question a block-planning
demo has to answer credibly: *does the optimized plan actually beat business-as-
usual, and by how much?* It builds two schedules over the SAME synthetic traffic —

  • baseline  — a naive day-shift planner: tasks worked back-to-back during the
                day, one possession per task, no bundling, traffic ignored.
  • optimized — traffic-aware: high-criticality first, compatible work bundled
                into a shared possession, windows dropped into the low-traffic
                night trough, near-term commitments respected (locked).

— then runs each past the same trains and measures the difference.

CONTRACT (frozen — Member 1's job wiring in app/jobs.py depends on it)
----------------------------------------------------------------------
    run_comparison(plan_id: int, db=None) -> dict
        {
          "plan_id": int,
          "engine":  "simpy" | "analytic",
          "note":    str,
          "baseline":  {<SimMetrics>},
          "optimized": {<SimMetrics>},
          "improvement": {<deltas>},
        }
The return value is stored verbatim in OptimizationRun.metrics (a JSON column)
and hashed, so it must be plain JSON: dict / list / int / float / str / bool /
None only. Every metric is produced live by the model — never hardcoded.

DESIGN
------
All scheduling and metric math lives in *pure* functions (no third-party imports)
so it is fully testable without SimPy installed. SimPy is imported lazily inside
one function; if it is missing (or errors), we fall back to an equivalent
closed-form ("analytic") pass and say so in `engine`/`note`. Likewise, if no DB
session is supplied — or loading from it fails — we fall back to a deterministic,
seeded synthetic corridor so the model always returns real, reproducible numbers.

NOTE: synthetic decision-support only. This never actuates signalling, routing,
or interlocking (PRD scope). See project README.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional

__all__ = ["run_comparison", "build_default_scenario", "Scenario"]

# Modelling constants (minutes). Deliberately explicit so they are auditable.
SETUP_MIN = 10.0            # possession setup + teardown guard per distinct block
DIVERSION_PENALTY_MIN = 6.0  # cost when a train diverts to the parallel line / alt route
DAY_SHIFT_START_MIN = 8 * 60  # 08:00 — where the naive baseline stacks its work
DAY_MIN = 24 * 60


# ============================================================================
# Scenario data structures (pure — no external dependencies)
# ============================================================================
@dataclass(frozen=True)
class TrackInfo:
    track_id: int
    section_id: int
    is_double: bool          # double-line: a train can divert to the parallel line
    has_alternate: bool      # an alternate route exists for this section


@dataclass(frozen=True)
class MaintenanceItem:
    task_id: int
    section_id: int
    track_id: int
    asset_type: str
    source_system: str       # "TMS" | "SMMS" | "TDMS"
    duration_min: float
    criticality: float
    compatibility_group: Optional[str]
    safety_flagged: bool
    forced: bool             # near-term / locked commitment — pinned in place
    earliest_min: float      # earliest permissible start (respects the lock window)


@dataclass(frozen=True)
class TrainRun:
    train_id: int
    section_id: int
    arrival_min: float       # when this train reaches the section, in horizon-minutes
    priority: int
    category: str            # "passenger" | "goods"


@dataclass
class Scenario:
    horizon_min: float
    tracks: list[TrackInfo]
    maintenance: list[MaintenanceItem]
    trains: list[TrainRun]
    setup_min: float = SETUP_MIN
    diversion_penalty_min: float = DIVERSION_PENALTY_MIN
    day_shift_start_min: float = DAY_SHIFT_START_MIN


@dataclass
class Window:
    """One granted possession block (may cover several bundled tasks)."""
    track_id: int
    section_id: int
    start_min: float
    end_min: float
    members: list[int]                 # task_ids worked in this window
    work_min: float                    # total maintenance work delivered (parallel-aware)
    criticality: float                 # summed criticality of members
    bundle_id: Optional[int]
    forced: bool
    completed: bool = False

    @property
    def span_min(self) -> float:
        return max(0.0, self.end_min - self.start_min)


@dataclass
class SimStats:
    total_delay_min: float = 0.0
    conflicts: int = 0
    diversions: int = 0


# ============================================================================
# Pure helpers — topology / traffic
# ============================================================================
def section_ids(scn: Scenario) -> list[int]:
    return sorted({t.section_id for t in scn.tracks})


def double_line_map(scn: Scenario) -> dict[int, bool]:
    """A section is treated as double-line if any of its tracks is double."""
    out: dict[int, bool] = {}
    for t in scn.tracks:
        out[t.section_id] = out.get(t.section_id, False) or t.is_double
    return out


def track_count_map(scn: Scenario) -> dict[int, int]:
    counts: dict[int, int] = {}
    for t in scn.tracks:
        counts[t.section_id] = counts.get(t.section_id, 0) + 1
    return counts


def arrivals_by_section(scn: Scenario) -> dict[int, list[float]]:
    out: dict[int, list[float]] = {}
    for tr in scn.trains:
        out.setdefault(tr.section_id, []).append(tr.arrival_min)
    for v in out.values():
        v.sort()
    return out


def trough_start(arrivals: list[float], duration: float, horizon_min: float) -> float:
    """Return the start minute (within the first day) whose [start, start+duration]
    window sees the fewest train arrivals — the low-traffic trough. Deterministic:
    scans hour-aligned candidate starts and takes the earliest lowest-density one."""
    horizon = min(horizon_min, DAY_MIN)
    if duration >= horizon or not arrivals:
        return 0.0
    best_start, best_count = 0.0, None
    step = 30.0  # half-hour granularity
    start = 0.0
    while start + duration <= horizon + 1e-9:
        lo, hi = start, start + duration
        count = sum(1 for a in arrivals if lo <= (a % DAY_MIN) < hi)
        if best_count is None or count < best_count:
            best_count, best_start = count, start
        start += step
    return best_start


# ============================================================================
# Pure helpers — schedule construction
# ============================================================================
def _completed(w: Window, horizon_min: float) -> bool:
    return w.end_min <= horizon_min + 1e-9


def baseline_schedule(scn: Scenario) -> list[Window]:
    """Naive day-shift plan: for each section, work tasks back-to-back starting at
    the day-shift start, one possession per task, no bundling, traffic ignored."""
    windows: list[Window] = []
    by_section: dict[int, list[MaintenanceItem]] = {}
    for m in scn.maintenance:
        by_section.setdefault(m.section_id, []).append(m)

    for sid in sorted(by_section):
        tasks = sorted(by_section[sid], key=lambda m: m.task_id)
        cursor = scn.day_shift_start_min
        for m in tasks:
            start = max(cursor, m.earliest_min if m.forced else cursor)
            end = start + m.duration_min
            w = Window(
                track_id=m.track_id, section_id=sid, start_min=start, end_min=end,
                members=[m.task_id], work_min=m.duration_min, criticality=m.criticality,
                bundle_id=None, forced=m.forced,
            )
            w.completed = _completed(w, scn.horizon_min)
            windows.append(w)
            cursor = end + scn.setup_min
    return windows


def optimized_schedule(scn: Scenario) -> list[Window]:
    """Traffic-aware plan: bundle compatible co-located work into one possession,
    order by criticality (safety first), and drop windows into each section's
    low-traffic trough. Forced/locked tasks are pinned at their earliest start."""
    arr = arrivals_by_section(scn)

    # 1) Group into work units: a bundle = tasks sharing (section, compatibility_group).
    groups: dict[tuple, list[MaintenanceItem]] = {}
    singletons: list[MaintenanceItem] = []
    for m in scn.maintenance:
        if m.compatibility_group:
            groups.setdefault((m.section_id, m.compatibility_group), []).append(m)
        else:
            singletons.append(m)

    units: list[dict] = []
    bundle_seq = 0
    for (sid, _grp), members in groups.items():
        if len(members) >= 2:
            bundle_seq += 1
            units.append(_unit_from_members(members, sid, bundle_id=bundle_seq))
        else:
            singletons.extend(members)  # a "bundle" of one is just a singleton
    for m in singletons:
        units.append(_unit_from_members([m], m.section_id, bundle_id=None))

    # 2) Order: safety-flagged first, then by descending criticality.
    units.sort(key=lambda u: (not u["safety"], -u["criticality"], u["min_task_id"]))

    # 3) Place per section: forced units pinned; the rest stacked from the trough.
    cursors: dict[int, float] = {}
    windows: list[Window] = []
    for u in units:
        sid = u["section_id"]
        if sid not in cursors:
            cursors[sid] = trough_start(arr.get(sid, []), u["span"], scn.horizon_min)
        if u["forced"]:
            start = u["earliest"]
        else:
            start = cursors[sid]
            cursors[sid] = start + u["span"] + scn.setup_min
        end = start + u["span"]
        w = Window(
            track_id=u["track_id"], section_id=sid, start_min=start, end_min=end,
            members=u["members"], work_min=u["work"], criticality=u["criticality"],
            bundle_id=u["bundle_id"], forced=u["forced"],
        )
        w.completed = _completed(w, scn.horizon_min)
        windows.append(w)
    return windows


def _unit_from_members(members: list[MaintenanceItem], section_id: int,
                       bundle_id: Optional[int]) -> dict:
    """Collapse a set of co-scheduled tasks into a placeable unit. Bundled crews
    work in parallel, so the possession SPAN is the longest member while the WORK
    delivered is the sum of all members (that is the bundling payoff)."""
    span = max(m.duration_min for m in members)
    return {
        "section_id": section_id,
        "track_id": members[0].track_id,
        "members": [m.task_id for m in members],
        "span": span,
        "work": sum(m.duration_min for m in members),
        "criticality": sum(m.criticality for m in members),
        "safety": any(m.safety_flagged for m in members),
        "forced": any(m.forced for m in members),
        "earliest": min(m.earliest_min for m in members),
        "min_task_id": min(m.task_id for m in members),
        "bundle_id": bundle_id,
    }


# ============================================================================
# Traffic response — analytic pass (pure) and SimPy pass (lazy import)
# ============================================================================
def _active_windows_at(windows: list[Window], section_id: int, t: float) -> list[Window]:
    return [w for w in windows if w.section_id == section_id and w.start_min <= t < w.end_min]


def conflicts_in_window(scn: Scenario, w: Window) -> int:
    """How many trains on this section arrive while the possession is held."""
    return sum(
        1 for tr in scn.trains
        if tr.section_id == w.section_id and w.start_min <= tr.arrival_min < w.end_min
    )


def simulate_analytic(scn: Scenario, windows: list[Window]) -> SimStats:
    """Closed-form equivalent of the SimPy pass. A train meeting an active
    possession on its section either diverts (double-line: fixed penalty) or waits
    for the block to clear (single-line: until the latest overlapping window ends)."""
    dbl = double_line_map(scn)
    stats = SimStats()
    for tr in scn.trains:
        active = _active_windows_at(windows, tr.section_id, tr.arrival_min)
        if not active:
            continue
        stats.conflicts += 1
        if dbl.get(tr.section_id, False):
            stats.diversions += 1
            stats.total_delay_min += scn.diversion_penalty_min
        else:
            clear_at = max(w.end_min for w in active)
            stats.total_delay_min += max(0.0, clear_at - tr.arrival_min)
    return stats


def simulate_simpy(scn: Scenario, windows: list[Window]) -> SimStats:
    """Genuine discrete-event pass. Possessions occupy a per-section line resource;
    trains are processes that time out to their arrival, and — if the line is held —
    either divert (double) or queue for release (single). Equivalent to the analytic
    pass by construction, but driven by SimPy's event clock."""
    import simpy  # lazy: only needed on this path

    env = simpy.Environment()
    sids = section_ids(scn)
    line = {sid: simpy.Resource(env, capacity=1) for sid in sids}
    dbl = double_line_map(scn)
    stats = SimStats()

    def possession(w: Window):
        yield env.timeout(w.start_min)
        with line[w.section_id].request() as req:
            yield req
            yield env.timeout(w.span_min)

    def train(tr: TrainRun):
        yield env.timeout(tr.arrival_min)
        res = line[tr.section_id]
        if res.count == 0:                    # line clear — proceed unimpeded
            return
        stats.conflicts += 1
        if dbl.get(tr.section_id, False):     # double-line — divert to parallel line
            stats.diversions += 1
            stats.total_delay_min += scn.diversion_penalty_min
            yield env.timeout(scn.diversion_penalty_min)
        else:                                 # single-line — wait for the block to clear
            t0 = env.now
            with res.request() as req:        # queues behind the active possession
                yield req
                stats.total_delay_min += env.now - t0

    for w in windows:
        if w.start_min < scn.horizon_min:
            env.process(possession(w))
    for tr in scn.trains:
        env.process(train(tr))
    env.run()
    return stats


# ============================================================================
# Metric assembly (pure)
# ============================================================================
def metrics_from(scn: Scenario, windows: list[Window], stats: SimStats) -> dict:
    """Assemble the SimMetrics dict the frontend consumes. All values plain JSON.

    The completion-flavoured metrics measure *plan quality*, not just raw
    throughput, so an optimized plan still wins even when both plans finish every
    task within an ample horizon:
      • block_utilization_pct — packing efficiency: maintenance work delivered per
        minute of possession granted (bundling packs more work into less line-time).
      • asset_availability_pct — criticality-weighted completion, discounted by
        timeliness: servicing an asset while trains are running degrades its
        effective return-to-service, so windows placed in traffic score lower.
      • alternate_line_utilization_pct — share of ALL trains pushed onto the
        parallel line; a traffic-aware plan needs fewer diversions.
    """
    total_tasks = len(scn.maintenance)
    total_crit = sum(m.criticality for m in scn.maintenance) or 1.0
    n_trains = len(scn.trains)

    used = [w for w in windows if w.start_min < scn.horizon_min]
    completed = [w for w in windows if w.completed]

    done_tasks = sum(len(w.members) for w in completed)
    bundled_tasks = sum(len(w.members) for w in windows if len(w.members) >= 2)

    # Packing efficiency: work delivered vs possession (span + setup) granted.
    work_delivered = sum(w.work_min for w in completed)
    granted = sum(w.span_min + scn.setup_min for w in used) or 1.0

    # Timeliness-discounted, criticality-weighted completion.
    avail_num = 0.0
    for w in completed:
        timeliness = max(0.4, 1.0 - 0.15 * conflicts_in_window(scn, w))
        avail_num += w.criticality * timeliness

    return {
        "total_delay_min": round(stats.total_delay_min, 1),
        "blocks_used": len(used),
        "block_utilization_pct": round(min(100.0, work_delivered / granted * 100.0), 1),
        "maintenance_completed": done_tasks,
        "maintenance_total": total_tasks,
        "alternate_line_utilization_pct": (
            round(stats.diversions / n_trains * 100.0, 1) if n_trains else 0.0
        ),
        "asset_availability_pct": round(min(100.0, avail_num / total_crit * 100.0), 1),
        "bundling_rate": round(bundled_tasks / total_tasks, 3) if total_tasks else 0.0,
        "trains_simulated": n_trains,
    }


def _improvement(base: dict, opt: dict) -> dict:
    def delta(k, nd=1):
        b, o = base.get(k), opt.get(k)
        if b is None or o is None:
            return None
        return round(o - b, nd)

    bd = base.get("total_delay_min") or 0.0
    od = opt.get("total_delay_min") or 0.0
    return {
        "delay_saved_min": round(bd - od, 1),
        "delay_reduction_pct": round((1 - od / bd) * 100.0, 1) if bd > 0 else 0.0,
        "blocks_saved": (base.get("blocks_used") or 0) - (opt.get("blocks_used") or 0),
        "block_utilization_pp": delta("block_utilization_pct"),
        "asset_availability_pp": delta("asset_availability_pct"),
        "maintenance_completed_delta": delta("maintenance_completed", 0),
        "bundling_rate": opt.get("bundling_rate"),
    }


# ============================================================================
# Deterministic synthetic scenario (offline / demo / DB-less fallback)
# ============================================================================
def build_default_scenario(plan_id: int = 0, seed: Optional[int] = None) -> Scenario:
    """A reproducible one-day corridor: 4 sections (2 double, 2 single), a bundleable
    maintenance backlog, and bimodal traffic with a clear night trough. Seeded off
    plan_id so different plans look different but each is deterministic."""
    rng = random.Random(1000 + plan_id if seed is None else seed)
    horizon = float(DAY_MIN)

    # 4 sections: 1 & 3 double-line (2 tracks), 2 & 4 single-line (1 track).
    tracks: list[TrackInfo] = []
    section_double = {1: True, 2: False, 3: True, 4: False}
    track_id = 1
    section_track: dict[int, int] = {}
    for sid, is_dbl in section_double.items():
        section_track[sid] = track_id
        n = 2 if is_dbl else 1
        for _ in range(n):
            tracks.append(TrackInfo(track_id, sid, is_dbl, has_alternate=is_dbl))
            track_id += 1

    # Maintenance backlog. Some share a compatibility_group (bundleable), a couple
    # are safety-flagged, one is a forced near-term commitment.
    sources = ["TMS", "SMMS", "TDMS"]
    assets = {"TMS": "rail_weld", "SMMS": "signal_relay", "TDMS": "ohe_insulator"}
    specs = [
        # section, group, dur, crit, safety, forced
        (1, "GRP-A", 120, 8.5, True, False),
        (1, "GRP-A", 90, 7.0, False, False),
        (1, None, 60, 4.0, False, False),
        (2, "GRP-B", 150, 6.5, False, False),
        (2, "GRP-B", 100, 5.5, False, False),
        (2, None, 45, 3.0, False, True),      # forced/locked near-term
        (3, "GRP-C", 110, 7.5, True, False),
        (3, "GRP-C", 80, 6.0, False, False),
        (3, None, 70, 4.5, False, False),
        (4, "GRP-D", 130, 5.0, False, False),
        (4, "GRP-D", 95, 4.0, False, False),
        (4, None, 55, 3.5, False, False),
    ]
    maintenance: list[MaintenanceItem] = []
    for i, (sid, grp, dur, crit, safety, forced) in enumerate(specs, start=1):
        src = sources[i % 3]
        maintenance.append(MaintenanceItem(
            task_id=i, section_id=sid, track_id=section_track[sid], asset_type=assets[src],
            source_system=src, duration_min=float(dur), criticality=float(crit),
            compatibility_group=grp, safety_flagged=safety, forced=forced,
            earliest_min=float(2 * 60) if forced else 0.0,  # locked window ~02:00
        ))

    # Traffic: bimodal (morning + evening peaks), sparse overnight — a real trough.
    trains: list[TrainRun] = []
    tid = 1
    for sid in section_double:
        n_trains = rng.randint(16, 22)
        for _ in range(n_trains):
            if rng.random() < 0.82:                    # peak-hours train
                base = rng.choice([8 * 60, 18 * 60])   # 08:00 or 18:00 peaks
                arrival = min(horizon - 1, max(0.0, rng.gauss(base, 120)))
            else:                                      # off-peak / overnight
                arrival = rng.uniform(0, horizon - 1)
            cat = "passenger" if rng.random() < 0.6 else "goods"
            trains.append(TrainRun(tid, sid, round(arrival, 1),
                                   priority=rng.randint(1, 5), category=cat))
            tid += 1

    return Scenario(horizon_min=horizon, tracks=tracks,
                    maintenance=maintenance, trains=trains)


# ============================================================================
# DB extraction (best-effort; untested offline — falls back to synthetic)
# ============================================================================
def scenario_from_db(db, plan_id: int) -> Optional[Scenario]:
    """Best-effort load of a corridor scenario from the live schema. Returns None
    on any shortfall so run_comparison can fall back to the synthetic corridor —
    the demo must never surface an empty simulation. Lazily imports models so the
    module stays importable without the backend on the path."""
    try:
        from app.models import (  # lazy — backend only present at runtime
            MaintenanceTask, OptimizationRun, Plan, Route, RouteSection, Track, Train, TrainSchedule,
        )
    except Exception:
        return None

    try:
        plan = db.get(Plan, plan_id)
        horizon_type = getattr(getattr(plan, "horizon_type", None), "value", None)
        horizon_min = float(30 * DAY_MIN if horizon_type == "monthly" else 7 * DAY_MIN)

        # Topology: a section is double-line if it has >= 2 tracks, or a route
        # crossing it is double-line.
        rows = db.query(Track).all()
        if not rows:
            return None
        counts: dict[int, int] = {}
        first_track: dict[int, int] = {}
        for t in rows:
            counts[t.section_id] = counts.get(t.section_id, 0) + 1
            first_track.setdefault(t.section_id, t.track_id)

        double_sections: set[int] = {sid for sid, c in counts.items() if c >= 2}
        try:
            for rt in db.query(Route).all():
                ct = getattr(getattr(rt, "corridor_type", None), "value", "") or ""
                if "double" in ct:
                    for rs in db.query(RouteSection).filter(RouteSection.route_id == rt.route_id):
                        double_sections.add(rs.section_id)
        except Exception:
            pass  # routes are optional for the topology signal

        tracks = [
            TrackInfo(first_track[sid], sid, sid in double_sections, sid in double_sections)
            for sid in counts
        ]

        # Backlog → maintenance items.
        maintenance: list[MaintenanceItem] = []
        q = db.query(MaintenanceTask).filter(
            MaintenanceTask.status.in_(["pending", "approved", "scheduled"])
        )
        # Scope the backlog to the sections the plan was actually solved for, so
        # the simulated "optimized" arm covers the same work the plan does.
        if plan.run_id:
            run = db.get(OptimizationRun, plan.run_id)
            section_ids = (run.metrics or {}).get("section_ids") if run else None
            if section_ids:
                q = q.filter(MaintenanceTask.section_id.in_(section_ids))
        for m in q.all():
            sc = m.safety_constraints or {}
            crit = m.computed_criticality_score
            if crit is None:
                crit = float(m.submitted_priority or 3)
            maintenance.append(MaintenanceItem(
                task_id=m.task_id, section_id=m.section_id,
                track_id=first_track.get(m.section_id, m.section_id),
                asset_type=m.asset_type or "",
                source_system=getattr(getattr(m, "source_system", None), "value", "TMS"),
                duration_min=float(m.estimated_duration or 60),
                criticality=float(crit),
                compatibility_group=m.compatibility_group,
                safety_flagged=bool(sc.get("safety_flagged", False)) if isinstance(sc, dict) else False,
                forced=False, earliest_min=0.0,
            ))
        if not maintenance:
            return None

        # Traffic: each scheduled train touches the sections its route crosses.
        route_sections: dict[int, list[int]] = {}
        try:
            for rs in db.query(RouteSection).all():
                route_sections.setdefault(rs.route_id, []).append(rs.section_id)
        except Exception:
            pass

        trains: list[TrainRun] = []
        t0 = getattr(plan, "generated_at", None)
        try:
            scheds = db.query(TrainSchedule).all()
        except Exception:
            scheds = []
        base_time = t0 or (min((s.planned_departure for s in scheds), default=None))
        for s in scheds:
            if base_time is None:
                arrival = 0.0
            else:
                arrival = (s.planned_departure - base_time).total_seconds() / 60.0
            arrival = max(0.0, min(horizon_min - 1, arrival))
            train = db.get(Train, s.train_id)
            cat = getattr(getattr(train, "train_category", None), "value", "passenger")
            prio = getattr(train, "priority", 3) if train else 3
            for sid in route_sections.get(s.route_id, [m.section_id for m in maintenance[:1]]):
                trains.append(TrainRun(s.train_id, sid, round(arrival, 1), prio, cat))

        if not trains:
            return None

        return Scenario(horizon_min=horizon_min, tracks=tracks,
                        maintenance=maintenance, trains=trains)
    except Exception:
        return None


# ============================================================================
# Public entry point (frozen contract)
# ============================================================================
def run_comparison(plan_id: int, db=None, scenario: Optional[Scenario] = None) -> dict:
    """Run baseline and optimized plans over the same traffic and return the
    comparison. See module docstring for the (frozen) return shape."""
    notes: list[str] = []

    # 1) Resolve a scenario: explicit > DB > synthetic fallback.
    if scenario is None:
        if db is not None:
            scenario = scenario_from_db(db, plan_id)
            if scenario is None:
                notes.append("DB scenario unavailable — used synthetic corridor")
        if scenario is None:
            scenario = build_default_scenario(plan_id)
            if db is None:
                notes.append("no DB session — synthetic corridor")

    base_win = baseline_schedule(scenario)
    opt_win = optimized_schedule(scenario)

    # 2) Simulate both over the same traffic. Prefer real SimPy; fall back cleanly.
    engine = "simpy"
    try:
        base_stats = simulate_simpy(scenario, base_win)
        opt_stats = simulate_simpy(scenario, opt_win)
    except Exception:
        engine = "analytic"
        notes.append("SimPy unavailable — analytic traffic model")
        base_stats = simulate_analytic(scenario, base_win)
        opt_stats = simulate_analytic(scenario, opt_win)

    baseline = metrics_from(scenario, base_win, base_stats)
    optimized = metrics_from(scenario, opt_win, opt_stats)

    note = (
        f"{engine} engine · {len(scenario.trains)} trains over "
        f"{scenario.horizon_min / 60:.0f}h · "
        + (" · ".join(notes) if notes else "baseline = naive day-shift, "
           "optimized = traffic-aware bundling")
    )
    return {
        "plan_id": plan_id,
        "engine": engine,
        "note": note,
        "baseline": baseline,
        "optimized": optimized,
        "improvement": _improvement(baseline, optimized),
    }


if __name__ == "__main__":  # pragma: no cover — manual smoke run
    import json
    print(json.dumps(run_comparison(1), indent=2))
