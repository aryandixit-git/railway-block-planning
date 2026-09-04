"""
Traffic & Route Engine — Member 2 (AI/ML & Optimization), Phase 5.

Given a candidate maintenance block, works out which trains it disrupts and what
to do about it (Master Plan §8):
  * double / multi-line corridor with a free parallel line  -> recommend REROUTE
  * single-line corridor (no alternate)                     -> recommend RESCHEDULE
    to a lower-traffic window (the single-line fallback the team plan was missing)

Public functions match the Solo runbook Phase 5 names and take a DB session.
Each delegates to a PURE helper (`_affected_in_window`, `_evaluate_alternate`,
`_recommend`) that operates on plain dicts, so both traffic branches are unit-
tested without a database.

Geometry note: "affected" is now scoped by LOCATION first — the block's section
(block -> track -> section) is mapped to the routes that traverse it via the
`route_sections` link, and only trains on those routes are then filtered by TIME
overlap. When no route<->section link exists yet (e.g. a partial fixture), the
engine degrades gracefully to the old time-only proxy across the shared corridor.
The optional PostGIS section geometry can refine this further; the recommendation
logic below is geometry-independent.

Window note: `window` throughout this module is the OCCUPANCY interval — when the
track is actually blocked — while `preferred_window` is the wider envelope the
work is *allowed* to land in, and is used ONLY to bound the reschedule search.
Passing an envelope in as `window` (the caller bug fixed in app/routers/traffic.py)
marks every train on the section as affected and asks `_evaluate_alternate` whether
the parallel line is empty for days on end, which no mainline is — so the REROUTE
branch becomes unreachable and every double-line section falls through to
RESCHEDULE. Keep the two apart.
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional


# --------------------------------------------------------------------------- #
# Pure helpers (no DB, no ORM) — the tested core
# --------------------------------------------------------------------------- #
def _to_dt(v: Any) -> Optional[datetime]:
    if v is None or isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _overlaps(a_start, a_end, b_start, b_end) -> bool:
    a_start, a_end = _to_dt(a_start), _to_dt(a_end)
    b_start, b_end = _to_dt(b_start), _to_dt(b_end)
    if None in (a_start, a_end, b_start, b_end):
        return False
    return a_start < b_end and b_start < a_end


def _affected_in_window(schedules: List[Dict[str, Any]], window: Dict[str, Any]) -> List[Dict[str, Any]]:
    """schedules: [{schedule_id, train_id, route_id, corridor_type, departure, arrival}]"""
    ws, we = window.get("start"), window.get("end")
    return [s for s in schedules if _overlaps(s["departure"], s["arrival"], ws, we)]


def _scope_to_section(schedules: List[Dict[str, Any]],
                      route_ids: Optional[List[int]]) -> List[Dict[str, Any]]:
    """Keep only schedules whose route traverses the block's section.

    `route_ids` is the set of routes serving that section (via `route_sections`).
    If it is None/empty — no geographic link is available for this section — we
    return the schedules unchanged, i.e. fall back to the time-only proxy so the
    engine still behaves on partial fixtures."""
    if not route_ids:
        return schedules
    keep = set(route_ids)
    return [s for s in schedules if s["route_id"] in keep]


def _evaluate_alternate(
    route_id: int,
    corridor_type: str,
    alternates: Dict[int, List[int]],
    schedules_by_route: Dict[int, List[Dict[str, Any]]],
    window: Dict[str, Any],
) -> Dict[str, Any]:
    """Is there a free alternate line for `route_id` during `window`?

    Single-line corridor -> never (no_alternate_available). Double-line -> check
    each alternate route for a train-free window; return the first free one.

    `window` must be the block's OCCUPANCY interval. The train-free test is exact
    (zero overlapping services), which is a fair question of a three-hour night
    possession and an impossible one of a multi-day envelope.
    """
    if str(corridor_type) in ("single-line", "single_line"):
        return {"available": False, "reason": "no_alternate_available", "route_id": route_id}

    alt_ids = alternates.get(route_id, [])
    if not alt_ids:
        # Double-line corridor, but no parallel route is on record for it. This
        # used to fall through to "alternate_congested", which sends an operator
        # hunting for traffic that was never the problem — the data is.
        return {"available": False, "reason": "no_alternate_registered", "route_id": route_id}

    for alt_id in alt_ids:
        conflicts = _affected_in_window(schedules_by_route.get(alt_id, []), window)
        if not conflicts:
            return {"available": True, "alternate_route_id": alt_id, "route_id": route_id}
    return {"available": False, "reason": "alternate_congested", "route_id": route_id}


def _best_reschedule_window(
    schedules: List[Dict[str, Any]],
    preferred_window: Dict[str, Any],
    duration_min: int,
    step_min: int = 60,
) -> Dict[str, Any]:
    """Scan candidate starts inside preferred_window; pick the one whose
    [start, start+duration] slice overlaps the fewest trains."""
    pw_s, pw_e = _to_dt(preferred_window.get("start")), _to_dt(preferred_window.get("end"))
    if pw_s is None or pw_e is None:
        return {"start": None, "end": None, "expected_conflicts": None}

    best, best_conf = None, None
    t = pw_s
    while t + timedelta(minutes=duration_min) <= pw_e:
        end = t + timedelta(minutes=duration_min)
        conf = sum(1 for s in schedules if _overlaps(s["departure"], s["arrival"], t, end))
        if best_conf is None or conf < best_conf:
            best, best_conf = t, conf
        if conf == 0:
            break
        t += timedelta(minutes=step_min)

    if best is None:  # window shorter than the task — fall back to its start
        best, best_conf = pw_s, len(schedules)
    return {
        "start": best.isoformat(),
        "end": (best + timedelta(minutes=duration_min)).isoformat(),
        "expected_conflicts": best_conf,
    }


# Why a reroute was impossible, in the operator's words. `_evaluate_alternate`
# already tells the three cases apart; `_recommend` used to discard that and print
# one string for all of them, so a double-line card read "no free alternate line"
# — untrue when a parallel line exists and is merely busy.
_GENERIC_NO_REROUTE = "no free alternate line — shift to off-peak window"
_NO_REROUTE_REASON = {
    "no_alternate_available":
        "single-line section — no parallel line exists; shift to an off-peak window",
    "no_alternate_registered":
        "double-line section with no parallel route on record — shift to an off-peak window",
    "alternate_congested":
        "the parallel line is occupied during the possession — shift to an off-peak window",
}


def _no_reroute_reason(reasons) -> str:
    """One cause across every affected route -> name it. Mixed causes (a section
    whose routes disagree) -> the generic wording, which is true of all of them."""
    reasons = set(reasons)
    if len(reasons) == 1:
        return _NO_REROUTE_REASON.get(next(iter(reasons)), _GENERIC_NO_REROUTE)
    return _GENERIC_NO_REROUTE


def _recommend(
    block_id: int,
    affected: List[Dict[str, Any]],
    alternates: Dict[int, List[int]],
    schedules_by_route: Dict[int, List[Dict[str, Any]]],
    window: Dict[str, Any],
    preferred_window: Optional[Dict[str, Any]],
    duration_min: int,
    corridor_by_route: Dict[int, str],
    section_schedules: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Reroute / reschedule / proceed for one block.

    `window` is the OCCUPANCY interval, `preferred_window` the envelope the work
    may land in — see the module docstring on why conflating them kills the
    reroute branch.

    `section_schedules` is every train on the block's section irrespective of time
    (`_scope_to_section` output, before the window filter). It is what the
    reschedule search should score candidate slots against. Left None we fall back
    to flattening `schedules_by_route`, i.e. hunting for a slot where the WHOLE
    NETWORK is quiet — trains on unrelated corridors then count against a local
    possession, which inflates `expected_conflicts` and can pass over a slot that
    is genuinely clear on this section.
    """
    affected_ids = sorted({s["train_id"] for s in affected})
    if not affected:
        return {"block_id": block_id, "affected_train_ids": [],
                "recommendation_type": "proceed",
                "details": {"reason": "no train conflicts in the maintenance window"}}

    # Try a reroute: any affected route with a genuinely free alternate line.
    reroutes = []
    blocked_reasons = []
    for route_id in sorted({s["route_id"] for s in affected}):
        ev = _evaluate_alternate(route_id, corridor_by_route.get(route_id, ""),
                                 alternates, schedules_by_route, window)
        if ev.get("available"):
            reroutes.append({"route_id": route_id, "alternate_route_id": ev["alternate_route_id"]})
        else:
            blocked_reasons.append(ev.get("reason") or "")

    if reroutes:
        return {"block_id": block_id, "affected_train_ids": affected_ids,
                "recommendation_type": "reroute",
                "details": {"reroutes": reroutes}}

    # Single-line / congested fallback: shift to the lowest-traffic window.
    candidates = (section_schedules if section_schedules is not None
                  else [s for lst in schedules_by_route.values() for s in lst])
    suggestion = _best_reschedule_window(candidates, preferred_window or window, duration_min) \
        if (preferred_window or window) else {"start": None, "end": None, "expected_conflicts": None}
    return {"block_id": block_id, "affected_train_ids": affected_ids,
            "recommendation_type": "reschedule",
            "details": {"reason": _no_reroute_reason(blocked_reasons),
                        "suggested_window": suggestion}}


# --------------------------------------------------------------------------- #
# DB-facing API (Solo runbook Phase 5 names). Lazy ORM import.
# --------------------------------------------------------------------------- #
def _corridor_value(ct) -> str:
    return ct.value if hasattr(ct, "value") else str(ct)


def _load_traffic(db):
    """Build the plain-dict traffic tables used by the pure helpers."""
    from app.models import AlternateRoute, Route, RouteSection, TrainSchedule  # lazy

    corridor_by_route: Dict[int, str] = {
        r.route_id: _corridor_value(r.corridor_type) for r in db.query(Route).all()
    }
    schedules_by_route: Dict[int, List[Dict[str, Any]]] = {}
    all_schedules: List[Dict[str, Any]] = []
    for s in db.query(TrainSchedule).all():
        row = {"schedule_id": s.schedule_id, "train_id": s.train_id, "route_id": s.route_id,
               "corridor_type": corridor_by_route.get(s.route_id, ""),
               "departure": s.planned_departure, "arrival": s.planned_arrival}
        schedules_by_route.setdefault(s.route_id, []).append(row)
        all_schedules.append(row)

    alternates: Dict[int, List[int]] = {}
    for a in db.query(AlternateRoute).all():
        alternates.setdefault(a.route_id, []).append(a.alternate_route_id)

    # Geographic link: section_id -> routes traversing it (via route_sections).
    routes_by_section: Dict[int, List[int]] = {}
    for rs in db.query(RouteSection).all():
        routes_by_section.setdefault(rs.section_id, []).append(rs.route_id)

    return corridor_by_route, schedules_by_route, all_schedules, alternates, routes_by_section


def _section_of_block(db, block_id: int) -> Optional[int]:
    """Resolve a block to its railway section: block -> track -> section."""
    from app.models import Block, Track  # lazy

    block = db.get(Block, block_id)
    if block is None:
        return None
    track = db.get(Track, block.track_id)
    return track.section_id if track else None


def get_affected_trains(db, block_id: int, window: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Trains disrupted by maintenance on `block_id`: scoped to the routes that
    traverse the block's section, then filtered by TIME overlap with its window."""
    from app.models import Block  # lazy

    if window is None:
        block = db.get(Block, block_id)
        window = {"start": block.start_time, "end": block.end_time} if block else {"start": None, "end": None}
    _, _, all_schedules, _, routes_by_section = _load_traffic(db)
    section_id = _section_of_block(db, block_id)
    scoped = _scope_to_section(all_schedules, routes_by_section.get(section_id))
    return _affected_in_window(scoped, window)


def evaluate_alternate_capacity(db, route_id: int, window: Dict[str, Any]) -> Dict[str, Any]:
    corridor_by_route, schedules_by_route, _, alternates, _ = _load_traffic(db)
    return _evaluate_alternate(route_id, corridor_by_route.get(route_id, ""),
                               alternates, schedules_by_route, window)


def recommend_traffic_response(db, block_id: int, window: Optional[Dict[str, Any]] = None,
                               preferred_window: Optional[Dict[str, Any]] = None,
                               duration_min: int = 60) -> Dict[str, Any]:
    from app.models import Block  # lazy

    block = db.get(Block, block_id)
    if window is None:
        window = {"start": block.start_time, "end": block.end_time} if block else {"start": None, "end": None}
    corridor_by_route, schedules_by_route, all_schedules, alternates, routes_by_section = _load_traffic(db)
    section_id = _section_of_block(db, block_id)
    scoped = _scope_to_section(all_schedules, routes_by_section.get(section_id))
    affected = _affected_in_window(scoped, window)
    return _recommend(block_id, affected, alternates, schedules_by_route, window,
                      preferred_window, duration_min, corridor_by_route,
                      section_schedules=scoped)
