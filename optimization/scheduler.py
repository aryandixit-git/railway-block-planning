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
  H5  Work happens only inside a permitted possession window on its own track —
      read verbatim from the available `Block` rows. This module holds NO window
      policy of its own: the data decides when a possession may be taken, so
      changing the policy is a seed change, not a solver change.

Objective (LEXICOGRAPHIC, priority order — §5). Maximized:
  T1 (weight W_BACKLOG) schedule high-criticality work  -> minimize overdue/safety backlog
  T2 (weight W_DELAY)   keep work out of the peak traffic window -> minimize train delay
  T3 (weight W_BUNDLE)  reward using a compatible bundle (fewer, shared windows)
  ---- proved optimal, then frozen ----
  T4 (tie-break)        earliest permitted possession NIGHT, weighted by criticality tier

T4 exists because T1-T3 never mention *when* a task runs, only whether. Outside
the peak window every placement therefore scored identically, so the optimum was
a plateau thousands of plans wide and two identical runs returned two different
Gantts. T4 collapses the plateau deterministically and in the operator's favour:
forced work takes the earliest permitted night, then high-criticality, then the
rest.

T1-T3 and T4 are solved in two phases rather than blended into one weighted sum
(with T4 scaled below T3). Blending is arithmetically equivalent but unprovable:
coupling "which tasks to drop" to "which night each survivor takes" across seven
disjoint possession windows is a packing proof CP-SAT does not close in 30s — or
in 300s. Measured on the 112-task network week: blended -> FEASIBLE at the cap;
T1-T3 alone -> OPTIMAL in 0.53s with the identical 111 tasks and 21 bundles. So
plan quality is now always proven, and only the cosmetic tie-break can truncate.
Phase 2 stops on CP-SAT *deterministic* time (TIE_DET_SECONDS), not the wall
clock, so a truncated tie-break still truncates at the same point on a fast
laptop and in a throttled container — otherwise the churn T4 removes comes
straight back in as machine-speed dependence.
"""
import hashlib
import json
import time
from typing import Any, Dict, List, Optional

from ortools.sat.python import cp_model

# ---- Weight constants (priority order; T1 >> T2 >> T3 >> T4). Per §5. --------
W_BACKLOG = 1000      # schedule a criticality point of work — dominates everything
W_DELAY = 40          # cost of one train disrupted by peak-window maintenance
W_BUNDLE = 25         # reward per compatible bundle actually used
SEVERE_OVERDUE_DAYS = 45   # at/above this a task is force-scheduled (hard H2)
START_GRID_MIN = 30   # possessions start on the half hour: legible, and halves the search
TIE_GRID_MIN = 1440   # T4 ranks by possession NIGHT, not by half-hour (see build_and_solve)
# Both phases stop on CP-SAT *deterministic* time so the plan never depends on how
# fast the box is. Measured headroom on the 501-task monthly horizon: phase 1
# proves optimality at 0.36 deterministic seconds, so 8.0 is ~20x more than the
# proof has ever needed — it exists to bound a pathological instance, not to
# truncate a normal one. Phase 2 is the opposite case: it never proves at network
# scale (not in 300s), so its budget IS the stopping rule, chosen where the
# tie-break value flattens (within ~1.6% of a 300s search for a fifth of a second).
PLAN_DET_SECONDS = 8.0
TIE_DET_SECONDS = 1.0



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
    det_seconds: float = 0.0,
    plan_det_seconds: float = 0.0,
    warm_start: Optional[Dict[int, int]] = None,
    workers: int = 1,
) -> Dict[str, Any]:
    """Pure CP-SAT solve over plain dicts. See module docstring for `problem` shape:

    problem = {
      horizon_minutes: int,
      crew_capacity: int, equipment_capacity: int,
      peak_start_min: int, peak_end_min: int, peak_trains: int,
      grid_min: int = 30,          # start times snap to this many minutes
      earliest_min: int = 0,       # lock window: non-forced work starts at/after this
      windows_by_track: {track_id: [(start_min, end_min), ...]},   # H5, optional
      tasks: [{task_id, track_id, duration, forced(bool), score(int),
               crew(int), equipment(int), tier(int?), ignore_windows(bool?)}],
      bundles: [{bundle_id, task_ids:[...], combined_duration, mode}],  # same-track only
    }

    `windows_by_track` is the ONLY thing that says when maintenance may be taken.
    Omit it (as the pure constraint tests do) and a task may start anywhere in
    the horizon; supply it and the solver confines every start to the union of
    the permitted windows on that task's own track. There is deliberately no
    window policy in this module — the data decides.
    """
    H = int(problem["horizon_minutes"])
    tasks = problem["tasks"]
    bundles = problem.get("bundles", [])
    peak_start = int(problem.get("peak_start_min", 0))
    peak_end = int(problem.get("peak_end_min", 0))
    peak_trains = int(problem.get("peak_trains", 0))
    has_peak = peak_end > peak_start and peak_trains > 0
    grid = max(1, int(problem.get("grid_min", 30)))
    earliest = max(0, int(problem.get("earliest_min", 0)))
    windows_by_track = problem.get("windows_by_track") or {}

    model = cp_model.CpModel()
    by_id = {t["task_id"]: t for t in tasks}

    def slot_domain(track_id, span, forced, ignore_win=False):
        """Allowed start SLOTS for a `span`-minute occupancy of `track_id`.

        Everything that restricts *when* work may happen funnels through here —
        the permitted windows (H5), the lock (non-forced work only), and the
        grid. Working in slots rather than minutes matters: an unaligned window
        edge would otherwise leave a start with no legal value and turn the whole
        model INFEASIBLE instead of just dropping one task. `[]` means "cannot be
        placed at all", which the caller converts into present == 0.
        """
        hi_start = max(0, H - span)
        wins = None if ignore_win else windows_by_track.get(track_id)
        base = [(int(a), int(b) - span) for a, b in wins] if wins else [(0, hi_start)]
        floor_min = 0 if forced else earliest      # forced work outranks the lock
        iv = []
        for lo, hi in base:
            lo, hi = max(lo, floor_min), min(hi, hi_start)
            if lo > hi:
                continue
            lo_slot, hi_slot = -(-lo // grid), hi // grid
            if lo_slot <= hi_slot:
                iv.append([lo_slot, hi_slot])
        return iv

    present, start, end, slot, max_slot = {}, {}, {}, {}, {}
    res_iv = {}          # resource-demand interval (present-based)
    unplaceable, locked_out = [], []
    for t in tasks:
        tid, d = t["task_id"], int(t["duration"])
        d = min(d, H)                                   # never longer than the horizon
        forced, ignore_win = bool(t.get("forced")), bool(t.get("ignore_windows"))
        hi_start = max(0, H - d)
        iv = slot_domain(t["track_id"], d, forced, ignore_win)
        if not iv:
            # Separate the two ways a task can be homeless, because they mean
            # different things to an operator: no permitted window on its track
            # is long enough (a data problem), or the lock swallowed the only
            # ones that were (a policy choice).
            (unplaceable if not slot_domain(t["track_id"], d, True, ignore_win) else locked_out).append(tid)

        present[tid] = model.NewBoolVar(f"present_{tid}")
        max_slot[tid] = hi_start // grid
        slot[tid] = model.NewIntVar(0, max_slot[tid], f"slot_{tid}")
        start[tid] = model.NewIntVar(0, hi_start, f"start_{tid}")
        model.Add(start[tid] == grid * slot[tid])
        end[tid] = model.NewIntVar(0, H, f"end_{tid}")
        model.Add(end[tid] == start[tid] + d)
        if iv:
            model.AddLinearExpressionInDomain(slot[tid], cp_model.Domain.FromIntervals(iv))
            if forced:
                model.Add(present[tid] == 1)            # H2: safety/overdue force-scheduled
        else:
            # Nowhere legal to put it. Drop it instead of returning INFEASIBLE —
            # a forced task with no window would otherwise sink the whole plan.
            model.Add(present[tid] == 0)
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
        anchor = tids[0]
        cd = min(int(b["combined_duration"]), H)
        # The merged occupancy is longer than any member, so it needs its own
        # H5 check: a bundle that cannot fit inside one permitted window is not
        # a bundle you can actually take, however compatible its members are.
        b_iv = slot_domain(by_id[anchor]["track_id"], cd,
                           any(by_id[tid].get("forced") for tid in tids),
                           all(by_id[tid].get("ignore_windows") for tid in tids))
        if not b_iv:
            continue
        bid = b["bundle_id"]
        use[bid] = model.NewBoolVar(f"use_bundle_{bid}")
        valid_bundles.append({**b, "task_ids": tids})
        model.AddLinearExpressionInDomain(
            slot[anchor], cp_model.Domain.FromIntervals(b_iv)
        ).OnlyEnforceIf(use[bid])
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
    # T4 (below) is a strict tie-break: it must never be able to outvote a real
    # decision. `tie_max` is the largest penalty T4 can possibly levy, so scaling
    # T1-T3 by `tie_max // W_BUNDLE + 1` makes even the cheapest of them
    # (W_BUNDLE, one bundle) worth more than every tie-break term combined. The
    # module constants keep their documented 1000/40/25 ratios; only the solve
    # works in scaled units.
    #
    # T4's granularity (`tie_grid_min`) is the one real cost/benefit dial in this
    # model. Penalising the exact start half-hour turns the solve into a weighted
    # -completion-time RCPSP, which CP-SAT can SOLVE quickly but cannot PROVE
    # optimal at corridor scale — and a solve that stops on the clock instead of
    # on a proof is timing-dependent, i.e. exactly the nondeterminism T4 exists to
    # remove. Penalising the possession NIGHT instead keeps the operational
    # meaning ("forced work goes on the earliest night it can"), is provable in
    # seconds, and leaves only within-window ordering to single-worker
    # determinism.
    tie_grid = max(grid, int(problem.get("tie_grid_min", 1440)))
    per_tie = max(1, tie_grid // grid)              # slots per tie-break bucket
    tiers = {
        t["task_id"]: int(t.get("tier")
                          or (3 if t.get("forced") else 2 if int(round(t["score"])) >= 60 else 1))
        for t in tasks
    }
    bucket = {}
    for tid, ms in max_slot.items():
        if ms:
            bucket[tid] = model.NewIntVar(0, ms // per_tie, f"tie_{tid}")
            inner = model.NewIntVar(0, per_tie - 1, f"tiein_{tid}")
            model.Add(slot[tid] == per_tie * bucket[tid] + inner)

    # The objective is LEXICOGRAPHIC, not a weighted sum: plan quality (T1-T3)
    # first, then the tie-break (T4). Two phases, not one blended objective with
    # T4 scaled below the others -- see the solve block for why that matters.
    plan_obj: List[Any] = []
    tie_obj: List[Any] = []

    # T1: schedule high-criticality work (dominant).
    for t in tasks:
        plan_obj.append(W_BACKLOG * int(round(t["score"])) * present[t["task_id"]])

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
            plan_obj.append(-W_DELAY * peak_trains * pp)

    # T3: reward compatible bundles actually used.
    for b in valid_bundles:
        plan_obj.append(W_BUNDLE * use[b["bundle_id"]])

    # T4: earliest permitted possession night, weighted by criticality tier.
    #
    # T1-T3 say nothing about WHERE in the horizon a task sits, so outside the
    # peak every placement scored identically and the optimum was a plateau
    # thousands of plans wide — two identical runs legitimately returned two
    # different Gantts, and work drifted to the far end of the week for no
    # reason. This collapses the plateau to one plan, and weighting by tier makes
    # the collapse mean something operationally: forced (safety / severely
    # overdue) work claims the earliest night it can be taken, then
    # high-criticality, then the rest.
    for tid, b in bucket.items():
        tie_obj.append(-tiers[tid] * b)

    plan_expr, tie_expr = sum(plan_obj), sum(tie_obj)


    # ---- Warm start (incremental re-optimization) ---------------------------
    if warm_start:
        for tid, s in warm_start.items():
            if tid in start:
                # Hint the grid slot, not the raw minute: a stale plan from a
                # coarser/finer grid would otherwise hint a start that no longer
                # has a legal value, and the whole hint gets discarded.
                model.AddHint(present[tid], 1)
                model.AddHint(slot[tid], max(0, min(int(s) // grid, max_slot[tid])))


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
    # ---- Lexicographic solve: plan quality first, tie-break second ----------
    #
    # Blending T4 into one weighted objective (scaled below T3 so it can never
    # outrank plan quality) is correct but unprovable at corridor scale: coupling
    # "which tasks to drop" to "which night each survivor takes" over seven
    # disjoint possession windows is a packing problem CP-SAT solves in under a
    # second and then spends the whole time budget failing to PROVE. Measured on
    # the 112-task network week: blended -> FEASIBLE at the 30s cap; T4 removed
    # -> OPTIMAL in 0.53s, same 111 tasks scheduled and same 21 bundles. So the
    # only thing the cap was buying was an unprovable tie-break.
    #
    # Splitting it recovers the proof. Phase 1 maximises T1-T3 alone and proves
    # it. Phase 2 pins that value as a constraint and maximises T4 over the
    # remaining plateau, which is a pure scheduling problem. The result is the
    # same lexicographic order the weights encoded, but each half is provable,
    # and W_BACKLOG/W_DELAY/W_BUNDLE keep their documented ratios with no
    # horizon-dependent rescaling.
    model.Maximize(plan_expr)
    if plan_det_seconds > 0:
        solver.parameters.max_deterministic_time = float(plan_det_seconds)
    status = solver.Solve(model)
    lex_status = [solver.StatusName(status)]
    plan_value = solver.ObjectiveValue() if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None
    # Per-Solve counters, so both phases have to be added up by hand.
    solve_sec, branches, conflicts = solver.WallTime(), solver.NumBranches(), solver.NumConflicts()
    det_used = [round(solver.deterministic_time, 3)]

    def _snapshot() -> Dict[str, Any]:
        return {
            "present": {tid: solver.Value(v) for tid, v in present.items()},
            "start": {tid: solver.Value(v) for tid, v in start.items()},
            "end": {tid: solver.Value(v) for tid, v in end.items()},
            "slot": {tid: solver.Value(v) for tid, v in slot.items()},
            "use": {bid: solver.Value(v) for bid, v in use.items()},
            "in_peak": {tid: bool(solver.Value(v)) for tid, v in in_peak.items()},
        }

    sol = _snapshot() if plan_value is not None else None
    tie_value = None
    if sol is not None and tie_obj:
        # Phase 1's own solution satisfies this, so phase 2 always starts from a
        # feasible incumbent -- it can only improve the tie-break, never the plan.
        model.Add(plan_expr == int(round(plan_value)))
        model.Maximize(tie_expr)
        # Pin phase 1's SELECTION (which tasks, which bundles) as well. T1 and T3
        # depend only on that, so this costs nothing a plateau move could have
        # won -- except a different equal-value selection that happened to allow
        # earlier nights, which is not worth the proof. What it buys is decisive:
        # phase 2 stops being "choose a subset AND pack it" and becomes pure
        # packing, which CP-SAT can prove. Without it phase 2 runs out the clock
        # and two identical runs return different Gantts again (measured).
        for tid, v in present.items():
            model.Add(v == int(sol["present"][tid]))
        for bid, v in use.items():
            model.Add(v == int(sol["use"][bid]))
        # Re-Solve is a fresh search, so hand it phase 1's plan as the hint or it
        # would rediscover the same placement from nothing. Any warm-start hint
        # from a prior run is stale by now and would fight this one.
        if hasattr(model, "ClearHints"):
            model.ClearHints()
        for tid, v in slot.items():
            model.AddHint(v, sol["slot"][tid])
        solver.parameters.repair_hint = True
        if det_seconds > 0:
            # Phase 2 is the one search that may legitimately fail to prove: on a
            # whole-network week, packing 111 possessions as early as their tier
            # warrants is provable in principle and not in 30s. Stopping it on the
            # WALL CLOCK would make the plan depend on how fast this particular box
            # is -- measured: three identical network runs, three different Gantts.
            # Deterministic time is CP-SAT's own machine-independent work measure,
            # so a truncated phase 2 still truncates at the same point on a laptop
            # and in a throttled container. max_time_in_seconds stays as the outer
            # safety net; phase 1's proof is never subject to this.
            solver.parameters.max_deterministic_time = float(det_seconds)
        left = float(max_seconds) - (time.perf_counter() - t0)
        solver.parameters.max_time_in_seconds = max(1.0, left)
        status = solver.Solve(model)
        lex_status.append(solver.StatusName(status))
        solve_sec += solver.WallTime()
        branches += solver.NumBranches()
        conflicts += solver.NumConflicts()
        det_used.append(round(solver.deterministic_time, 3))
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            sol = _snapshot()          # else keep phase 1's plan; only T4 is lost
            tie_value = solver.ObjectiveValue()
    wall = time.perf_counter() - t0

    # OPTIMAL only when BOTH halves proved it -- reporting phase 2's status alone
    # would call a truncated phase-1 search optimal, and vice versa.
    feasible = sol is not None
    status_name = ("OPTIMAL" if all(s == "OPTIMAL" for s in lex_status)
                   else "FEASIBLE" if feasible else lex_status[0])
    # Is this plan REPRODUCIBLE? Phase 1 can stop for three reasons, and only one
    # of them breaks reproducibility:
    #   proved optimality        -> reproducible (there is nothing to choose)
    #   deterministic budget out -> reproducible (CP-SAT's own machine-independent
    #                               work measure: same truncation point everywhere)
    #   outer wall-clock guard   -> NOT reproducible; the incumbent depends on how
    #                               fast this box happened to be, so two identical
    #                               runs return different Gantts.
    # The third case IS the churn bug. It cannot happen at the seeded scale (phase 1
    # proves the 112-task week in ~10s of a 30s cap) but it returns the moment the
    # dataset outgrows the cap -- measured: a 3x backlog gives 344 in-horizon tasks,
    # phase 1 is cut off at the cap having spent 1.1 of its 8.0 deterministic
    # seconds, and two solves of identical rows disagree on 250 tasks. So detect it
    # and say so, rather than leaving an operator to discover it as a reshuffle.
    plan_proven = lex_status[0] == "OPTIMAL"
    plan_wall_limited = bool(
        feasible and not plan_proven
        and (plan_det_seconds <= 0 or det_used[0] < float(plan_det_seconds) - 1e-6))
    schedule, present_ids, bundles_used = [], [], []
    if feasible:
        used_anchor = {}
        for b in valid_bundles:
            if sol["use"][b["bundle_id"]]:
                bundles_used.append(b["bundle_id"])
                for tid in b["task_ids"]:
                    used_anchor[tid] = b["bundle_id"]
        for t in tasks:
            tid = t["task_id"]
            if sol["present"][tid]:
                present_ids.append(tid)
                schedule.append({
                    "task_id": tid, "track_id": t["track_id"],
                    "start_min": sol["start"][tid], "end_min": sol["end"][tid],
                    "in_bundle": tid in used_anchor, "bundle_id": used_anchor.get(tid),
                    "in_peak": sol["in_peak"].get(tid, False),
                    "forced": bool(t.get("forced")),
                })
    unscheduled = [t["task_id"] for t in tasks if t["task_id"] not in present_ids]
    return {
        "status": status_name,
        "lex_status": lex_status,
        # Did phase 1 prove plan quality, and if not, was it cut off by the wall
        # clock (machine-dependent incumbent) rather than its deterministic budget?
        # `reproducible` is the one an operator cares about: false means re-running
        # this exact input may legitimately return a different plan.
        "plan_proven": plan_proven,
        "plan_wall_limited": plan_wall_limited,
        "reproducible": bool(plan_proven or not plan_wall_limited),
        # CP-SAT deterministic time actually consumed, per phase. This is the
        # machine-independent cost of the solve; wall_time_sec is not.
        "det_time_sec": det_used,
        "feasible": feasible,
        # Plan quality (T1-T3) only. The tie-break is deliberately excluded: it is
        # a plateau selector, not a measure of the plan, and mixing it in would
        # make two runs that scheduled identical work look unequal.
        "objective": plan_value if feasible else None,
        # T4's own value (0 = every task on its earliest permitted night). Exposed
        # for tuning the phase-2 budget, not for comparing plans.
        "objective_tie": tie_value,
        # track_id is int for real block-tracks but a "free-N" string for tasks
        # with no block, so coerce to str in the sort key — a mixed int/str tuple
        # raises TypeError when two slots share a start_min. task_id last makes
        # the key total (bundle members share both track and start), so the row
        # order is a function of the plan alone, not of dict iteration.
        "schedule": sorted(schedule, key=lambda x: (x["start_min"], str(x["track_id"]), x["task_id"])),
        "present_task_ids": present_ids,
        "unscheduled_task_ids": unscheduled,
        # Why the unscheduled ones lost: no permitted window on their track is
        # long enough, or the lock removed every window they could have used.
        # Everything else was a genuine capacity/criticality trade-off.
        "unplaceable_task_ids": sorted(unplaceable),
        "locked_out_task_ids": sorted(locked_out),
        "bundles_used": bundles_used,
        "grid_min": grid,
        "earliest_min": earliest,
        "solve_time_sec": round(solve_sec, 3),
        "wall_time_sec": round(wall, 3),
        "num_branches": branches,
        "num_conflicts": conflicts,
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


def _naive_utc(dt):
    """Normalise to naive-UTC so DB rows (naive) and ISO strings (usually aware)
    can be compared at all — mixing the two raises TypeError mid-solve."""
    if dt is None:
        return None
    if isinstance(dt, str):
        from datetime import datetime
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is not None:
        from datetime import timezone
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _merge_windows(wins):
    """Sort + coalesce touching/overlapping (start, end) minute pairs."""
    out = []
    for w0, w1 in sorted(wins):
        if out and w0 <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], w1))
        else:
            out.append((w0, w1))
    return out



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

    # Anchor minute-0 at the earliest relevant time so tasks & trains share a clock.
    blocks = db.query(Block).all()
    sched_rows = db.query(TrainSchedule).all()
    anchors = [b.start_time for b in blocks if b.start_time] + \
              [s.planned_departure for s in sched_rows]
    origin = _floor_hour(min(anchors)) if anchors else _floor_hour(datetime.now(timezone.utc))
    horizon_end = origin + timedelta(minutes=horizon_min)

    block_track = {b.block_id: b.track_id for b in blocks}
    section_of_track = {tr.track_id: tr.section_id for tr in db.query(Track).all()}

    # --- H5 input: when may a possession be taken? ----------------------------
    # Straight off the Block rows, and nowhere else. This module holds no window
    # policy: widen the seeded windows and more work fits, withdraw a block and
    # nothing may be scheduled in it. `availability_status` earns its keep here.
    windows_by_track: Dict[Any, List] = {}
    for b in blocks:
        if (b.availability_status or "").strip().lower() != "available":
            continue
        if not b.start_time or not b.end_time:
            continue
        w0, w1 = max(0, _to_min(b.start_time, origin)), min(horizon_min, _to_min(b.end_time, origin))
        if w1 > w0:
            windows_by_track.setdefault(b.track_id, []).append((w0, w1))
    windows_by_track = {k: _merge_windows(v) for k, v in windows_by_track.items()}
    # A task with no block has no track either, so it may use any permitted
    # window in its own section.
    section_windows: Dict[Any, List] = {}
    for track_id, wins in windows_by_track.items():
        sec = section_of_track.get(track_id)
        if sec is not None:
            section_windows.setdefault(sec, []).extend(wins)
    section_windows = {k: _merge_windows(v) for k, v in section_windows.items()}

    scope = set(section_ids or [])
    task_rows, skipped_out_of_horizon = [], 0
    for t in db.query(MaintenanceTask).all():
        # Scope by GEOGRAPHY, not by column. A task belongs to whichever section
        # owns the track its block sits on; MaintenanceTask.section_id is only a
        # fallback for block-less tasks. Filtering on the column alone is what
        # used to leak another section's tracks into a scoped plan.
        tr = block_track.get(t.block_id)
        sec = section_of_track.get(tr) if tr is not None else t.section_id
        if scope and sec not in scope:
            continue
        # `preferred_window` finally reaches the solver: a task the depot wants
        # in three weeks does not belong in this week's problem, and loading the
        # whole 30-day backlog into a 7-day horizon made triage look far worse
        # than it is.
        pw_start = _naive_utc((t.preferred_window or {}).get("start"))
        if pw_start is not None and pw_start >= _naive_utc(horizon_end):
            skipped_out_of_horizon += 1
            continue
        task_rows.append(t)

    # --- Lock: near-term commitments are not up for renegotiation ------------
    # `lock_first_hours` used to reach nothing but Plan.locked_until, which is
    # why changing it changed the plan not at all. It is now a real constraint.
    now_min = _to_min(_naive_utc(datetime.now(timezone.utc)), _naive_utc(origin))
    lock_min = max(0, min(horizon_min, now_min + lock_first_hours * 60))

    tasks, bundle_input = [], []
    for t in task_rows:
        track_id = block_track.get(t.block_id) or f"free-{t.task_id}"
        if track_id not in windows_by_track:
            sec = section_of_track.get(block_track.get(t.block_id)) or t.section_id
            if sec in section_windows:
                windows_by_track[track_id] = section_windows[sec]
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
            # T4 ordering tier: force-scheduled work first, then high criticality.
            "tier": 3 if forced else 2 if float(score) >= 60 else 1,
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
            "forced": True, "score": float(top_score) + 1.0, "tier": 3,
            # The crew figure the operator typed is the crew figure modelled —
            # capped at the pool, since you cannot dispatch crew you don't have.
            # It used to be max(), which silently replaced any input at or below
            # capacity with the whole pool and made the field inert.
            "crew": min(max(0, ev_crew), crew_cap), "equipment": 0,
            # An emergency is by definition unplanned: it is not confined to the
            # permitted possession windows the planned backlog must respect.
            "ignore_windows": True,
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
        "grid_min": START_GRID_MIN, "earliest_min": lock_min,
        "tie_grid_min": TIE_GRID_MIN,
        "windows_by_track": windows_by_track,
        "tasks": tasks, "bundles": bundles,
    }

    # The wall cap is a hang guard, not a quality dial — the deterministic budgets
    # above are what actually stop the search. Scale it with the horizon: a 30-day
    # plan has ~5x the intervals of a 7-day one and legitimately takes longer to
    # presolve, and a cap that bites would truncate phase 1 to a machine-dependent
    # incumbent, i.e. put the churn bug straight back.
    wall_cap = int(getattr(settings, "SOLVER_MAX_SECONDS", 30)) * max(1, horizon_days // 7)
    result = build_and_solve(problem, max_seconds=wall_cap,
                             plan_det_seconds=PLAN_DET_SECONDS,
                             det_seconds=TIE_DET_SECONDS, warm_start=warm_start)

    # Turn solver minutes back into wall-clock ISO for the dashboard / sim, and
    # enrich each row with the display metadata the berth-board needs (asset
    # type / source system / forced). This lets GET /optimization/{run_id}
    # surface the full plan-task detail straight from run.metrics["schedule"] —
    # no separate plan-detail endpoint or mock adapter required.
    task_meta = {t.task_id: t for t in task_rows}
    scoped_tracks = [tr for tr, sec in sorted(section_of_track.items())
                     if not scope or sec in scope]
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

    # Content fingerprint of the PLAN — which work, on which track, at which
    # minute, in which bundle. Deliberately excludes everything that is a property
    # of the run rather than the plan: plan_id, wall/solve times, branch counts,
    # and the lock boundary (anchored to "now", so two runs a minute apart differ
    # by a minute while planning the same possessions).
    #
    # OptimizationRun.output_hash cannot serve this purpose: it hashes the whole
    # solve() return, so it changes on every run by construction. That is correct
    # for its job (approval-time integrity of one run's output) and actively
    # misleading as a plan identity — a planner re-running the same inputs saw two
    # different fingerprints and concluded the plan had churned when it had not.
    plan_hash = hashlib.sha256(json.dumps(
        {"schedule": sorted([r["task_id"], str(r["track_id"]), r["start_min"], r["end_min"],
                             r.get("bundle_id")] for r in result["schedule"]),
         "bundles_used": sorted(result["bundles_used"])},
        sort_keys=True).encode("utf-8")).hexdigest()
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
        # Lexicographic solve: [plan-quality phase, tie-break phase]. Plan quality
        # is expected to be OPTIMAL always; a FEASIBLE second entry means the
        # tie-break stopped on its deterministic budget, which changes only WHICH
        # night equally-good work takes, never which work is done.
        "lex_status": result.get("lex_status"),
        # Reproducibility of THIS plan (see build_and_solve): false means phase 1
        # was cut off by the wall-clock guard, so the same input may re-solve to a
        # different plan. The dashboard surfaces it instead of letting the operator
        # discover it as an unexplained reshuffle.
        "plan_proven": result.get("plan_proven"),
        "plan_wall_limited": result.get("plan_wall_limited"),
        "reproducible": result.get("reproducible"),
        # Identity of the PLAN's content (see above). Two runs of the same inputs
        # must show the same plan_hash; OptimizationRun.output_hash will not, since
        # it also covers per-run timings.
        "plan_hash": plan_hash,
        "det_time_sec": result.get("det_time_sec"),
        "objective_tie": result.get("objective_tie"),
        "tie_grid_min": TIE_GRID_MIN,
        # --- why the plan looks the way it does (H5 / lock / grid) ------------
        # The lock is now a constraint, not a label: non-forced work starts at or
        # after lock_min. The UI shades that region on the Gantt.
        "lock_first_hours": lock_first_hours,
        "lock_min": lock_min,
        "lock_until_iso": (origin + timedelta(minutes=lock_min)).isoformat(),
        "start_grid_min": START_GRID_MIN,
        # Permitted possession capacity, read straight off the Block rows. Widen
        # the windows in the seed and `possession_capacity_min` rises with them.
        # Counted over the real tracks THIS run covers: the `free-N` pseudo-track
        # entries are per-task copies of their section's windows, so including
        # them would multiply the same capacity by the number of block-less tasks.
        "maint_windows": sum(len(windows_by_track.get(tr, ())) for tr in scoped_tracks),
        "possession_capacity_min": sum(w1 - w0 for tr in scoped_tracks
                                       for w0, w1 in windows_by_track.get(tr, ())),
        "tracks_in_scope": len(scoped_tracks),
        # The resource pools H3 (AddCumulative) metered this run against, straight
        # from the Resource row counts. simulation/corridor_sim.py reads these so the
        # baseline arm is held to the same gangs and tampers the plan was.
        "crew_capacity": crew_cap,
        "equipment_capacity": equip_cap,
        "tasks_out_of_horizon": skipped_out_of_horizon,
        "unplaceable_task_ids": result["unplaceable_task_ids"],
        "locked_out_task_ids": result["locked_out_task_ids"],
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
                        *, max_seconds: int = 30, det_seconds: float = 0.0,
                        plan_det_seconds: float = 0.0, workers: int = 1) -> dict:
    """Warm-started re-solve: hint the previous solution so the solver only
    repairs what the new event disturbed (Master Plan §6). Pure — mirrors
    build_and_solve so it's testable without a DB."""
    warm = {row["task_id"]: row["start_min"] for row in previous_schedule}
    return build_and_solve(problem, max_seconds=max_seconds, det_seconds=det_seconds,
                           plan_det_seconds=plan_det_seconds, warm_start=warm, workers=workers)
