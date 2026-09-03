"""
Corridor simulation — baseline vs optimized (Member 3, Phase 7A).

WHAT THIS IS
------------
A discrete-event corridor model that answers the one question a block-planning
demo has to answer credibly: *does the optimized plan actually beat business-as-
usual, and by how much?* It builds two schedules over the SAME synthetic traffic —

  • baseline  — business-as-usual: possessions booked first-come-first-served in
                the SAME permitted windows the solver is bound by, one task per
                block, no bundling, traffic ignored. (Offline, with no window data,
                it degrades to the original naive day-shift planner.)
  • optimized — **the CP-SAT plan itself**, replayed window-for-window from
                OptimizationRun.metrics["schedule"] (`windows_from_plan`). When
                there is no plan to replay (no DB session, or a run that predates
                the schedule payload) it falls back to `optimized_schedule`, a
                traffic-aware greedy placer, and says so in `note`.

— then runs each past the same trains and measures the difference.

Both arms get the same tracks, the same permitted possession windows and the same
horizon; the only difference is judgement. That symmetry is load-bearing: an
unconstrained baseline "completes" work the plan is not permitted to touch, which
inverts every completion metric and makes the optimizer look worse the more
faithfully it obeys the possession policy.

Replaying the real plan is the other half of the point. The greedy placer shares
this module's own assumptions with the baseline, so pitting the two against each
other measured nothing about the solver and could not lose. Replaying
metrics["schedule"] means the simulation can genuinely disagree with CP-SAT —
which is what makes agreement worth reporting.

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
from datetime import datetime
from typing import Optional

__all__ = ["run_comparison", "build_default_scenario", "Scenario", "windows_from_plan"]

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
    # Resource demand, from MaintenanceTask.required_resources. Appended with
    # defaults so positional construction elsewhere keeps working. These are what
    # CP-SAT's H3 (AddCumulative) meters, and they are usually the BINDING
    # constraint — not line-time. A baseline that ignores them books gangs and
    # tampers that do not exist.
    crew: int = 1
    equipment: int = 0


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
    # The CP-SAT plan being simulated, verbatim from OptimizationRun.metrics
    # ["schedule"]. When present the optimized arm REPLAYS it instead of running
    # its own heuristic — otherwise the comparison measures this module's greedy
    # placer against its own naive placer and says nothing about the solver.
    plan_rows: Optional[list[dict]] = None
    # Permitted possession windows per track, in solver minutes, from the available
    # Block rows. BOTH arms are bound by these: a naive planner is naive about
    # ordering and bundling, not free to block the line outside its permitted
    # window. Without this the baseline is not business-as-usual, it is a fantasy
    # with unlimited line-time, and it "completes" work the plan is not allowed to.
    windows_by_track: Optional[dict[int, list[tuple[float, float]]]] = None
    # Network-wide resource pools (Resource rows), the same numbers CP-SAT meters
    # with AddCumulative. 0 = unknown → the constraint is not applied.
    crew_capacity: int = 0
    equipment_capacity: int = 0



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
    # Delay from trains held behind a possession that blocks EVERY track on their
    # section, split out because it behaves nothing like a diversion: a diversion
    # costs one fixed penalty, a wait costs however long the possession still has
    # to run. A handful of waits can therefore outweigh a hundred diversions, and
    # without the split `total_delay_min` looks inexplicable when it moves.
    wait_min: float = 0.0

    @property
    def waits(self) -> int:
        return self.conflicts - self.diversions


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


def tracks_by_section(scn: Scenario) -> dict[int, list[int]]:
    """track_ids per section, sorted. The unit of occupancy is the TRACK, not the
    section: CP-SAT's H1 (AddNoOverlap) is per track, so two possessions on the two
    tracks of a double-line section are legal and simultaneous. Modelling occupancy
    per section would serialize exactly the parallelism the solver planned."""
    out: dict[int, list[int]] = {}
    for t in scn.tracks:
        out.setdefault(t.section_id, []).append(t.track_id)
    for v in out.values():
        v.sort()
    return out


def alternate_map(scn: Scenario) -> dict[int, bool]:
    """A section offers an off-corridor alternate route if any of its tracks says so."""
    out: dict[int, bool] = {}
    for t in scn.tracks:
        out[t.section_id] = out.get(t.section_id, False) or t.has_alternate
    return out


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
    """Business-as-usual planning. Two flavours, picked by whether the scenario
    knows its permitted possession windows:

    * windows known (the DB path) → `_baseline_in_windows`: the naive planner is
      naive about ORDER and BUNDLING, not free to ignore the possession policy.
      It gets exactly the line-time CP-SAT gets, and is measured on what it does
      with it.
    * no windows (synthetic / offline) → the original naive day-shift plan: per
      section, tasks worked back-to-back from the day-shift start, traffic ignored.
    """
    if scn.windows_by_track:
        return _baseline_in_windows(scn)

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


def _fits(booked: list[tuple[float, float, int]], start: float, end: float,
          need: int, cap: int) -> bool:
    """Would adding `need` units of a pool over [start, end) exceed `cap`?

    Mirrors CP-SAT's H3 (`AddCumulative`) on the network-wide crew and equipment
    pools. Load only ever rises at an interval start, so testing `start` plus every
    booked start falling inside the candidate span is sufficient. `cap == 0` means
    the pool size is unknown, and the constraint is simply not applied.
    """
    if need <= 0 or cap <= 0:
        return True
    for p in [start] + [b0 for (b0, _b1, _d) in booked if start < b0 < end]:
        load = sum(d for (b0, b1, d) in booked if b0 <= p < b1)
        if load + need > cap:
            return False
    return True


def _baseline_in_windows(scn: Scenario) -> list[Window]:
    """First-come-first-served possession booking inside the permitted windows.

    This is the honest counterfactual for the CP-SAT plan: same tracks, same
    windows, same horizon, same crew and equipment pools — the only difference is
    judgement. The naive planner takes tasks in submission order (task_id), gives
    each its own possession, never bundles compatible work, and never looks at the
    traffic profile. It is bound by the same lock boundary (`earliest_min`, carried
    from the solver's lock_min) — nobody gets to retroactively book the frozen near
    term — and it cannot book a gang or a tamper that is already out on another
    job. Whatever will not fit is left in the backlog, exactly as the solver leaves
    work unscheduled — so `maintenance_completed` compares like with like instead of
    rewarding the arm that ignored the policy.
    """
    windows: list[Window] = []
    # Booking cursor per (track, window): where the next possession can start.
    free: dict[int, list[list[float]]] = {
        tr: [[w0, w1] for w0, w1 in sorted(wins)]
        for tr, wins in scn.windows_by_track.items()
    }
    # Network-wide resource ledgers — the same pools CP-SAT meters with H3.
    crew_booked: list[tuple[float, float, int]] = []
    equip_booked: list[tuple[float, float, int]] = []

    for m in sorted(scn.maintenance, key=lambda m: m.task_id):
        need = m.duration_min
        placed = False
        for slot in free.get(m.track_id, ()):
            base = max(slot[0], m.earliest_min)
            # Candidate starts: the cursor, then each moment a booked gang or
            # tamper comes free. "Nothing free right now → try later tonight →
            # else try tomorrow night." No demand levelling, just first-fit.
            for start in [base] + sorted({e for (_s, e, _d) in crew_booked + equip_booked
                                          if base < e <= slot[1]}):
                end = start + need
                if end > slot[1] + 1e-9 or end > scn.horizon_min + 1e-9:
                    break                       # candidates ascend — no later one fits
                if not (_fits(crew_booked, start, end, m.crew, scn.crew_capacity)
                        and _fits(equip_booked, start, end, m.equipment,
                                  scn.equipment_capacity)):
                    continue
                slot[0] = end + scn.setup_min   # one task per possession, plus guard
                if m.crew > 0:
                    crew_booked.append((start, end, m.crew))
                if m.equipment > 0:
                    equip_booked.append((start, end, m.equipment))
                w = Window(
                    track_id=m.track_id, section_id=m.section_id,
                    start_min=start, end_min=end, members=[m.task_id],
                    work_min=m.duration_min, criticality=m.criticality,
                    bundle_id=None, forced=m.forced,
                )
                w.completed = _completed(w, scn.horizon_min)
                windows.append(w)
                placed = True
                break
            if placed:
                break
    windows.sort(key=lambda w: (w.start_min, w.track_id, w.members[0]))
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


def windows_from_plan(scn: Scenario, schedule_rows: list[dict]) -> list[Window]:
    """Replay the CP-SAT plan: turn OptimizationRun.metrics["schedule"] rows into
    possession windows verbatim. This is the optimized arm whenever a real plan is
    available — `start_min`/`end_min` are the solver's own numbers, untouched, so the
    simulation is evaluating the plan rather than re-deriving one.

    Rows sharing a `bundle_id` become ONE possession (that is what a bundle is: one
    block, several crews). Rows with no bundle_id are singletons. A row whose task is
    not in the scenario is skipped — the scenario is the authority on what exists.

    The solver lanes an unblocked task on a pseudo-track named "free-N" (it has no
    Block, so no real track); those are mapped back to the item's own track_id, which
    `scenario_from_db` took from Block.track_id.
    """
    by_id = {m.task_id: m for m in scn.maintenance}
    groups: dict[tuple, list[MaintenanceItem]] = {}
    order: list[tuple] = []
    bundles: dict[tuple, Optional[int]] = {}
    starts: dict[tuple, float] = {}
    ends: dict[tuple, float] = {}

    for row in schedule_rows:
        raw_task = row.get("task_id")
        try:
            m = by_id.get(int(raw_task))
        except (TypeError, ValueError):
            m = None
        if m is None:
            continue
        raw_bundle = row.get("bundle_id")
        try:
            bid = None if raw_bundle in (None, "") else int(raw_bundle)
        except (TypeError, ValueError):
            bid = None
        key = ("b", bid) if bid is not None else ("t", m.task_id)
        r_start = float(row.get("start_min") or 0.0)
        r_end = float(row.get("end_min") or 0.0)
        if key not in groups:
            groups[key] = []
            order.append(key)
            bundles[key] = bid
            starts[key], ends[key] = r_start, r_end
        else:
            # Solver rows in one bundle share a window; be tolerant of rounding.
            starts[key] = min(starts[key], r_start)
            ends[key] = max(ends[key], r_end)
        groups[key].append(m)

    windows: list[Window] = []
    for key in order:
        members = sorted(groups[key], key=lambda m: m.task_id)
        u = _unit_from_members(members, members[0].section_id, bundle_id=bundles[key])
        w = Window(
            track_id=u["track_id"], section_id=u["section_id"],
            start_min=starts[key], end_min=ends[key],
            members=u["members"], work_min=u["work"], criticality=u["criticality"],
            bundle_id=u["bundle_id"], forced=u["forced"],
        )
        w.completed = _completed(w, scn.horizon_min)
        windows.append(w)
    windows.sort(key=lambda w: (w.start_min, w.track_id, w.members[0]))
    return windows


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


# The conflict rule, stated once so both engines below implement the same thing
# (asserted by test_simpy_event_loop_matches_analytic_pass):
#
#   held = tracks of this section carrying an active possession at the arrival
#   • no track held                       → the train passes, no conflict
#   • some track free, or an alternate     → conflict + DIVERSION (fixed penalty)
#     route exists
#   • every track on the section held      → conflict + WAIT until the first track
#                                            frees (min over held tracks of the
#                                            latest overlapping end)
#
# The middle case is why per-track occupancy matters: on a double-line section the
# solver may take one track and leave the other for traffic. Charging that train a
# full block-clearance wait — as a per-section resource does — makes the simulation
# punish precisely the parallelism the plan was optimizing for.
def simulate_analytic(scn: Scenario, windows: list[Window]) -> SimStats:
    """Closed-form equivalent of the SimPy pass, implementing the rule above."""
    per_section = tracks_by_section(scn)
    alt = alternate_map(scn)
    stats = SimStats()
    for tr in scn.trains:
        active = _active_windows_at(windows, tr.section_id, tr.arrival_min)
        if not active:
            continue
        stats.conflicts += 1
        all_tracks = per_section.get(tr.section_id) or []
        held: dict[int, float] = {}
        for w in active:
            held[w.track_id] = max(held.get(w.track_id, 0.0), w.end_min)
        free_track = len(held) < len(all_tracks)
        if free_track or alt.get(tr.section_id, False):
            stats.diversions += 1
            stats.total_delay_min += scn.diversion_penalty_min
        else:
            clear_at = min(held.values())          # first track to free up
            waited = max(0.0, clear_at - tr.arrival_min)
            stats.wait_min += waited
            stats.total_delay_min += waited
    return stats


def simulate_simpy(scn: Scenario, windows: list[Window]) -> SimStats:
    """Genuine discrete-event pass. Each TRACK is a unit-capacity resource; trains are
    processes that time out to their arrival and then apply the rule above. Equivalent
    to the analytic pass by construction, but driven by SimPy's event clock."""
    import simpy  # lazy: only needed on this path

    env = simpy.Environment()
    per_section = tracks_by_section(scn)
    alt = alternate_map(scn)
    known_tracks = {t.track_id for t in scn.tracks}
    line = {tid: simpy.Resource(env, capacity=1)
            for tid in known_tracks | {w.track_id for w in windows}}
    stats = SimStats()

    def possession(w: Window):
        yield env.timeout(w.start_min)
        with line[w.track_id].request() as req:
            yield req
            yield env.timeout(w.span_min)

    def train(tr: TrainRun):
        yield env.timeout(tr.arrival_min)
        all_tracks = per_section.get(tr.section_id) or []
        held = [tid for tid in all_tracks if line[tid].count > 0]
        if not held:                              # every track clear — proceed
            return
        stats.conflicts += 1
        if len(held) < len(all_tracks) or alt.get(tr.section_id, False):
            stats.diversions += 1                 # parallel track / alternate route
            stats.total_delay_min += scn.diversion_penalty_min
            yield env.timeout(scn.diversion_penalty_min)
        else:                                     # fully blocked — wait for the first
            t0 = env.now                          # track to free up
            reqs = [line[tid].request() for tid in held]
            yield env.any_of(reqs)
            stats.wait_min += env.now - t0
            stats.total_delay_min += env.now - t0
            for req in reqs:                      # both calls are no-ops on a request
                req.cancel()                      # that was not granted / not queued
                req.resource.release(req)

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
      • block_utilization_pct — of the line-time we took, how much was productive
        possession rather than setup/teardown guard. Bundling n tasks into one block
        pays n-1 setups back, so it moves this number. It is a ratio of the same
        window set on both sides, so it is a true percentage — no clamp.
      • crew_parallelism — work delivered per minute of possession held. 1.0 means
        every block ran one crew; >1.0 is the bundling payoff. This is the quantity
        that used to be reported AS block_utilization_pct, where it exceeded 100%
        and was silently clamped — it is a multiplier, not a percentage.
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

    # Productive possession vs. total line-time granted (possession + setup guard).
    held = sum(w.span_min for w in used)
    granted = held + scn.setup_min * len(used)
    # Crew-hours delivered per minute of possession — the bundling multiplier.
    done_span = sum(w.span_min for w in completed)
    work_delivered = sum(w.work_min for w in completed)

    # Timeliness-discounted, criticality-weighted completion.
    avail_num = 0.0
    for w in completed:
        timeliness = max(0.4, 1.0 - 0.15 * conflicts_in_window(scn, w))
        avail_num += w.criticality * timeliness

    return {
        "total_delay_min": round(stats.total_delay_min, 1),
        "blocks_used": len(used),
        "block_utilization_pct": round(held / granted * 100.0, 1) if granted else 0.0,
        "possession_granted_min": round(granted, 1),
        "work_delivered_min": round(work_delivered, 1),
        "crew_parallelism": round(work_delivered / done_span, 2) if done_span else 0.0,
        "maintenance_completed": done_tasks,
        "maintenance_total": total_tasks,
        "alternate_line_utilization_pct": (
            round(stats.diversions / n_trains * 100.0, 1) if n_trains else 0.0
        ),
        "asset_availability_pct": round(min(100.0, avail_num / total_crit * 100.0), 1),
        "bundling_rate": round(bundled_tasks / total_tasks, 3) if total_tasks else 0.0,
        "trains_simulated": n_trains,
        "conflicts": stats.conflicts,
        # The delay decomposition. total_delay_min = diversions x penalty + wait_min,
        # and the two halves move independently: bundling cuts the number of
        # possessions (fewer diversions) while making each one longer (a costlier
        # wait for anything caught behind it on a fully-blocked section).
        "diversions": stats.diversions,
        "waits": stats.waits,
        "wait_min": round(stats.wait_min, 1),
        "diversion_delay_min": round(stats.total_delay_min - stats.wait_min, 1),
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
        # Why the delay moved. `delay_saved_min` on its own is unreadable at these
        # counts: a plan that removes 18 possessions but makes one of them long
        # enough to hold a single train an extra hour posts a NET LOSS driven by
        # one event. These two say which half moved.
        "diversion_delay_saved_min": round(
            (base.get("diversion_delay_min") or 0.0)
            - (opt.get("diversion_delay_min") or 0.0), 1),
        "wait_delay_saved_min": round(
            (base.get("wait_min") or 0.0) - (opt.get("wait_min") or 0.0), 1),
        "blocks_saved": (base.get("blocks_used") or 0) - (opt.get("blocks_used") or 0),
        "block_utilization_pp": delta("block_utilization_pct"),
        "asset_availability_pp": delta("asset_availability_pct"),
        "maintenance_completed_delta": delta("maintenance_completed", 0),
        "bundling_rate": opt.get("bundling_rate"),
        "crew_parallelism": opt.get("crew_parallelism"),
        "possession_saved_min": round(
            (base.get("possession_granted_min") or 0.0)
            - (opt.get("possession_granted_min") or 0.0), 1),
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
def _naive(value) -> Optional[datetime]:
    """Coerce an ISO string or datetime to a naive datetime, or None. Everything in
    this module works in naive local minutes off one origin; mixing an aware and a
    naive datetime raises, which the caller would swallow as 'no DB scenario'."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def _minutes_since(when, origin: datetime) -> float:
    dt = _naive(when)
    return 0.0 if dt is None else (dt - origin).total_seconds() / 60.0


def scenario_from_db(db, plan_id: int) -> Optional[Scenario]:
    """Best-effort load of a corridor scenario from the live schema. Returns None
    on any shortfall so run_comparison can fall back to the synthetic corridor —
    the demo must never surface an empty simulation. Lazily imports models so the
    module stays importable without the backend on the path.

    Everything here is aligned to the solver's own frame of reference so the two
    are directly comparable: minute 0 is metrics["origin_iso"] (the solver's origin,
    not the plan's generated_at), occupancy is per Track row (not one track per
    section), each task's lane is its Block.track_id (the same lane CP-SAT used), and
    `forced`/`earliest_min` come from the plan rather than being assumed away."""
    try:
        from app.models import (  # lazy — backend only present at runtime
            Block, MaintenanceTask, OptimizationRun, Plan, Route, RouteSection, Track,
            Train, TrainSchedule,
        )
    except Exception:
        return None

    try:
        plan = db.get(Plan, plan_id)
        horizon_type = getattr(getattr(plan, "horizon_type", None), "value", None)
        horizon_min = float(30 * DAY_MIN if horizon_type == "monthly" else 7 * DAY_MIN)

        # The plan's optimization run carries the schedule, the solver origin and
        # the lock boundary. All optional: a run predating them still simulates.
        run_metrics: dict = {}
        if getattr(plan, "run_id", None):
            run = db.get(OptimizationRun, plan.run_id)
            if run and isinstance(run.metrics, dict):
                run_metrics = run.metrics
        plan_rows = run_metrics.get("schedule") or None
        if not isinstance(plan_rows, list):
            plan_rows = None
        scope = run_metrics.get("section_ids") or None
        lock_min = float(run_metrics.get("lock_min") or 0.0)
        forced_ids: set[int] = set()
        sched_ids: set[int] = set()
        for row in (plan_rows or []):
            try:
                tid = int(row.get("task_id"))
            except (TypeError, ValueError):
                continue
            sched_ids.add(tid)
            if row.get("forced"):
                forced_ids.add(tid)

        # THE CANDIDATE SET — the work this run was actually asked to plan.
        # The solver only considers tasks whose preferred_window opens inside the
        # horizon; metrics["tasks_out_of_horizon"] counts the rest, and on the seeded
        # network that is the large majority of the backlog. Both arms have to draw
        # from the same set: hand the baseline the whole multi-month backlog and it
        # "completes" more jobs than the plan does purely because it was given work
        # the solver was never given, which inverts every completion metric.
        candidates: Optional[set[int]] = None
        if plan_rows is not None:
            candidates = set(sched_ids)
            for tid in (run_metrics.get("unscheduled_task_ids") or []):
                try:
                    candidates.add(int(tid))
                except (TypeError, ValueError):
                    continue

        # ONE clock, resolved before anything is converted to minutes. The solver's
        # minute 0 is metrics["origin_iso"]; anchoring on plan.generated_at instead
        # would put the replayed windows and the traffic on two different axes, so a
        # possession placed in the night trough could land in the morning peak purely
        # from the offset between the two anchors.
        base_origin = _naive(run_metrics.get("origin_iso")) or _naive(
            getattr(plan, "generated_at", None))

        # Topology: one TrackInfo per real track. A section is double-line if it has
        # >= 2 tracks, or a route crossing it is double-line.
        rows = db.query(Track).all()
        if not rows:
            return None
        counts: dict[int, int] = {}
        section_of_track: dict[int, int] = {}
        for t in rows:
            counts[t.section_id] = counts.get(t.section_id, 0) + 1
            section_of_track[t.track_id] = t.section_id

        double_sections: set[int] = {sid for sid, c in counts.items() if c >= 2}
        routes_per_section: dict[int, set[int]] = {}
        try:
            for rs in db.query(RouteSection).all():
                routes_per_section.setdefault(rs.section_id, set()).add(rs.route_id)
            for rt in db.query(Route).all():
                ct = getattr(getattr(rt, "corridor_type", None), "value", "") or ""
                if "double" in ct:
                    for rs in db.query(RouteSection).filter(RouteSection.route_id == rt.route_id):
                        double_sections.add(rs.section_id)
        except Exception:
            pass  # routes are optional for the topology signal

        tracks = [
            TrackInfo(t.track_id, t.section_id,
                      t.section_id in double_sections,
                      # An alternate route is an OFF-corridor escape — a second route
                      # crossing this section. A double-line section's parallel track
                      # is not that: it is its own TrackInfo, and diverting onto it
                      # now depends on it actually being free.
                      has_alternate=len(routes_per_section.get(t.section_id, ())) >= 2)
            for t in sorted(rows, key=lambda r: r.track_id)
        ]
        if scope:
            tracks = [t for t in tracks if t.section_id in set(scope)]
            if not tracks:
                return None
        in_scope_tracks = {t.track_id for t in tracks}

        # Backlog → maintenance items, laned by Block.track_id exactly as the solver
        # lanes them, and scoped by TRACK OWNERSHIP (not MaintenanceTask.section_id,
        # which can disagree with the block's track — that was bug 1).
        track_of_block: dict[int, int] = {}
        windows_by_track: dict[int, list[tuple[float, float]]] = {}
        try:
            for b in db.query(Block).all():
                track_of_block[b.block_id] = b.track_id
                # Same permitted domain the solver builds (H5): available blocks
                # only, converted to solver minutes off the shared origin.
                if base_origin is None or b.start_time is None or b.end_time is None:
                    continue
                if (getattr(b, "availability_status", "") or "") != "available":
                    continue
                w0 = _minutes_since(b.start_time, base_origin)
                w1 = _minutes_since(b.end_time, base_origin)
                if w1 > w0:
                    windows_by_track.setdefault(b.track_id, []).append((w0, w1))
        except Exception:
            pass

        maintenance: list[MaintenanceItem] = []
        q = db.query(MaintenanceTask).filter(
            MaintenanceTask.status.in_(["pending", "approved", "scheduled"])
        )
        for m in q.all():
            track_id = track_of_block.get(m.block_id) if m.block_id else None
            section_id = section_of_track.get(track_id, m.section_id) if track_id else m.section_id
            if track_id is None:
                # No block: it has no lane. Put it on the section's lowest track so
                # it still occupies something physical.
                track_id = min((tid for tid, sid in section_of_track.items()
                                if sid == section_id), default=None)
            if track_id is None or track_id not in in_scope_tracks:
                continue
            if candidates is not None:
                if m.task_id not in candidates:
                    continue                    # not in this run's problem at all
            elif base_origin is not None:
                # No schedule to read the candidate set off (a legacy run): mirror
                # the solver's own horizon filter so the greedy arm and the baseline
                # still face the same backlog.
                pw = m.preferred_window if isinstance(m.preferred_window, dict) else {}
                pw_start = _naive(pw.get("start"))
                if pw_start is not None and \
                        (pw_start - base_origin).total_seconds() / 60.0 >= horizon_min:
                    continue
            sc = m.safety_constraints or {}
            crit = m.computed_criticality_score
            if crit is None:
                crit = float(m.submitted_priority or 3)
            # Resource demand exactly as the solver reads it (H3). A missing "crew"
            # key means one gang, matching the solver's own default.
            rr = m.required_resources if isinstance(m.required_resources, dict) else {}
            try:
                need_crew = int(rr.get("crew", 1) or 0)
            except (TypeError, ValueError):
                need_crew = 1
            try:
                need_equip = int(rr.get("equipment", 0) or 0)
            except (TypeError, ValueError):
                need_equip = 0
            maintenance.append(MaintenanceItem(
                task_id=m.task_id, section_id=section_id, track_id=track_id,
                asset_type=m.asset_type or "",
                source_system=getattr(getattr(m, "source_system", None), "value", "TMS"),
                duration_min=float(m.estimated_duration or 60),
                criticality=float(crit),
                compatibility_group=m.compatibility_group,
                safety_flagged=bool(sc.get("safety_flagged", False)) if isinstance(sc, dict) else False,
                forced=m.task_id in forced_ids,
                # The solver exempts forced work from the lock and holds everything
                # else until lock_min — carry that same boundary, don't assume 0.
                earliest_min=0.0 if m.task_id in forced_ids else lock_min,
                crew=need_crew, equipment=need_equip,
            ))
        if not maintenance:
            return None

        # Resource pools: Resource row counts, the same numbers the solver hands to
        # AddCumulative. Read from the run metrics when the solver recorded them so
        # both arms are metered against one figure; fall back to counting rows.
        crew_cap = int(run_metrics.get("crew_capacity") or 0)
        equip_cap = int(run_metrics.get("equipment_capacity") or 0)
        if not crew_cap or not equip_cap:
            try:
                from app.models import Resource, ResourceType
                for rtype, attr in ((ResourceType.crew, "crew"),
                                    (ResourceType.equipment, "equipment")):
                    n = db.query(Resource).filter(Resource.type == rtype).count()
                    if attr == "crew":
                        crew_cap = crew_cap or n
                    else:
                        equip_cap = equip_cap or n
            except Exception:
                pass

        # Traffic: each scheduled train touches the sections its route crosses.
        route_sections: dict[int, list[int]] = {}
        try:
            for rs in db.query(RouteSection).all():
                route_sections.setdefault(rs.route_id, []).append(rs.section_id)
        except Exception:
            pass

        trains: list[TrainRun] = []
        try:
            scheds = db.query(TrainSchedule).all()
        except Exception:
            scheds = []
        # Last resort only: no solver origin and no plan timestamp, so the earliest
        # departure becomes minute 0. windows_by_track is empty in that case, which
        # is deliberate — with no shared axis there is no window to enforce.
        base_time = base_origin or _naive(
            min((s.planned_departure for s in scheds if s.planned_departure), default=None))
        in_scope_sections = {t.section_id for t in tracks}
        fallback_section = maintenance[0].section_id
        cat_of: dict[int, tuple[str, int]] = {}
        dropped_out_of_horizon = 0
        for s in scheds:
            if s.planned_departure is None:
                continue
            arrival = 0.0 if base_time is None else _minutes_since(s.planned_departure, base_time)
            # DROP traffic outside the horizon; do not clamp it. Clamping ran every
            # later departure onto the horizon's last minute, which on the seeded
            # 30-day timetable piled ~1000 phantom arrivals into one instant of the
            # simulated week — a fake rush hour that both arms then had to dodge.
            if arrival < 0.0 or arrival > horizon_min - 1:
                dropped_out_of_horizon += 1
                continue
            if s.train_id not in cat_of:
                train = db.get(Train, s.train_id)
                cat_of[s.train_id] = (
                    getattr(getattr(train, "train_category", None), "value", "passenger"),
                    getattr(train, "priority", 3) if train else 3,
                )
            cat, prio = cat_of[s.train_id]
            for sid in route_sections.get(s.route_id, [fallback_section]):
                if sid in in_scope_sections:
                    trains.append(TrainRun(s.train_id, sid, round(arrival, 1), prio, cat))

        if not trains:
            return None

        return Scenario(horizon_min=horizon_min, tracks=tracks,
                        maintenance=maintenance, trains=trains, plan_rows=plan_rows,
                        # Clipped to the horizon exactly as the solver clips them, so
                        # neither arm can book line-time the plan could not have used.
                        windows_by_track={
                            tr: sorted((w0, min(w1, horizon_min)) for w0, w1 in w
                                       if w0 < horizon_min)
                            for tr, w in windows_by_track.items() if tr in in_scope_tracks
                        } or None,
                        crew_capacity=crew_cap, equipment_capacity=equip_cap)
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
    # The optimized arm is the CP-SAT plan itself whenever there is one to replay.
    # The greedy placer is only a fallback: it shares every assumption with the
    # baseline it is compared against, so on its own it cannot lose — and therefore
    # proves nothing about the solver.
    if scenario.plan_rows:
        opt_win = windows_from_plan(scenario, scenario.plan_rows)
        if opt_win:
            notes.append(f"optimized arm = CP-SAT plan replayed ({len(opt_win)} possessions)")
        else:
            opt_win = optimized_schedule(scenario)
            notes.append("plan had no replayable rows — greedy fallback")
    else:
        opt_win = optimized_schedule(scenario)
        notes.append("no CP-SAT schedule on this plan — greedy fallback")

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
        f"{scenario.horizon_min / 60:.0f}h · baseline = "
        + ("FCFS in the same permitted windows" if scenario.windows_by_track
           else "naive day-shift")
        + ("".join(f" · {n}" for n in notes))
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
