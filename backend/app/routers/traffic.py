"""
Traffic & route recommendations (Phase 5 wiring — Member 1 API, Member 2 engine).

GET /traffic/recommendations
  For every block that carries planned maintenance, ask Member 2's traffic
  engine (optimization.traffic_engine) how the modelled traffic should respond —
  reroute onto the parallel line (double-line), reschedule to an off-peak window
  (single-line), or proceed unaffected — then enrich the engine's raw output with
  the geography and per-train detail the frontend TrafficView renders.

The engine is DB-heavy but stateless, so we load the traffic tables ONCE here and
drive its pure helpers directly rather than calling the per-block public wrapper
in a loop (which would reload every table for each block).
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Block, MaintenanceTask, RailwaySection, Track, User
from app.schemas import TrafficRecommendationOut
from app.security.auth import get_current_user

router = APIRouter(prefix="/traffic", tags=["traffic"])

# Maintenance tasks in these states no longer contend for a block window.
_INACTIVE_STATUSES = {"completed", "done", "cancelled", "rejected"}


def _iso(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)


def _naive_utc(v: Any) -> Optional[datetime]:
    """Coerce an ISO string or datetime to a naive-UTC datetime.

    Block/schedule columns are ``TIMESTAMP WITHOUT TIME ZONE`` (naive), but
    ``preferred_window`` is stored as JSON ISO strings carrying a ``+00:00``
    offset, so parsing it yields tz-aware datetimes. Comparing the two inside
    Member 2's engine raises "can't compare offset-naive and offset-aware
    datetimes". Normalise everything we hand the engine to naive-UTC — the
    codebase's convention (see security/audit.py) — so windows and schedules
    are on the same clock.
    """
    if v is None:
        return None
    if not isinstance(v, datetime):
        try:
            v = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            return None
    if v.tzinfo is not None:
        v = v.astimezone(timezone.utc).replace(tzinfo=None)
    return v


def _naive_window(window: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not window:
        return window
    return {"start": _naive_utc(window.get("start")), "end": _naive_utc(window.get("end"))}


def _duration_min(task: Optional[MaintenanceTask], window: Dict[str, Any]) -> int:
    if task is not None and task.estimated_duration:
        return int(task.estimated_duration)
    start, end = window.get("start"), window.get("end")
    if isinstance(start, datetime) and isinstance(end, datetime):
        mins = int((end - start).total_seconds() // 60)
        if mins > 0:
            return mins
    return 60


@router.get("/recommendations", response_model=List[TrafficRecommendationOut])
def traffic_recommendations(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    # Pure-helper core + traffic tables, loaded once for all candidate blocks.
    from optimization.traffic_engine import (  # lazy: repo-root package
        _affected_in_window,
        _load_traffic,
        _recommend,
        _scope_to_section,
    )

    (corridor_by_route, schedules_by_route, all_schedules,
     alternates, routes_by_section) = _load_traffic(db)

    section_name = {s.section_id: s.name for s in db.query(RailwaySection).all()}
    section_of_track = {t.track_id: t.section_id for t in db.query(Track).all()}

    # Candidate blocks: those with active planned maintenance, keyed to the first
    # task so we inherit its preferred window + duration. Fall back to any block
    # that carries a scheduled possession window if no task references a block.
    task_for_block: Dict[int, MaintenanceTask] = {}
    for task in db.query(MaintenanceTask).filter(MaintenanceTask.block_id.isnot(None)).all():
        if (task.status or "").lower() in _INACTIVE_STATUSES:
            continue
        task_for_block.setdefault(task.block_id, task)

    if task_for_block:
        blocks = [(db.get(Block, bid), task_for_block[bid]) for bid in task_for_block]
    else:
        blocks = [
            (b, None)
            for b in db.query(Block)
            .filter(Block.start_time.isnot(None), Block.end_time.isnot(None))
            .limit(25)
            .all()
        ]

    out: List[Dict[str, Any]] = []
    for block, task in blocks:
        if block is None:
            continue

        preferred_window = task.preferred_window if task else None
        # OCCUPANCY vs ENVELOPE — the bug this endpoint used to have. The block row
        # is when the track is actually blocked (a night possession, hours). A
        # task's preferred_window is the wider span the work is *allowed* to land
        # in: data/generate_synthetic_data.py writes block.start_time -> +2..5 DAYS.
        # Letting the envelope win here meant "affected trains" became every
        # service touching the section over several days — saturated, and identical
        # for two different blocks — and it asked the engine whether the parallel
        # line was train-free for five continuous days, which no mainline is. So no
        # double-line section could ever be rerouted; every card fell through to
        # reschedule. The envelope still bounds the reschedule search, below.
        block_window = ({"start": block.start_time, "end": block.end_time}
                        if block.start_time and block.end_time else None)
        window = block_window or preferred_window or {"start": None, "end": None}
        # Normalise to naive-UTC before handing anything to the engine, whose
        # datetime comparisons can't mix the tz-aware preferred_window strings
        # with the naive schedule columns.
        eng_window = _naive_window(window)
        eng_pref = _naive_window(preferred_window)
        section_id = section_of_track.get(block.track_id)
        route_ids = routes_by_section.get(section_id)

        scoped = _scope_to_section(all_schedules, route_ids)
        affected = _affected_in_window(scoped, eng_window)
        # `scoped` goes in twice on purpose: time-filtered for "who is affected
        # now", and whole for the reschedule search, which has to score slots the
        # block does not currently cover. Without the second the engine falls back
        # to network-wide traffic and counts trains on unrelated corridors.
        rec = _recommend(
            block.block_id, affected, alternates, schedules_by_route, eng_window,
            eng_pref, _duration_min(task, eng_window), corridor_by_route,
            section_schedules=scoped,
        )

        # corridor_type is a display hint — double-line if any route serving the
        # section (or, absent a geographic link, any affected route) is double.
        routes_to_check = route_ids or sorted({s["route_id"] for s in affected})
        is_double = any("double" in (corridor_by_route.get(r, "") or "") for r in routes_to_check)

        details = dict(rec.get("details") or {})
        # Expand route-level reroutes to the specific trains riding each route.
        trains_by_route: Dict[int, List[int]] = {}
        for s in affected:
            trains_by_route.setdefault(s["route_id"], []).append(s["train_id"])
        reroutes = [
            {"train_id": tid, "from_route_id": rr["route_id"],
             "alternate_route_id": rr["alternate_route_id"]}
            for rr in (details.get("reroutes") or [])
            for tid in sorted(set(trains_by_route.get(rr["route_id"], [])))
        ]
        reason = details.get("reason")
        if rec["recommendation_type"] == "reroute" and not reason:
            reason = ("Parallel line is free during the maintenance window — "
                      "affected services rerouted onto the alternate route.")

        out.append({
            "block_id": rec["block_id"],
            "section_id": section_id,
            "section_name": section_name.get(section_id) if section_id is not None else None,
            "corridor_type": "double_line" if is_double else "single_line",
            "recommendation_type": rec["recommendation_type"],
            "affected_train_ids": rec["affected_train_ids"],
            "window": {"start": _iso(eng_window.get("start")), "end": _iso(eng_window.get("end"))},
            "details": {
                "reroutes": reroutes or None,
                "suggested_window": details.get("suggested_window"),
                "reason": reason,
            },
        })

    # Most disruptive first: reroute/reschedule ahead of proceed, then by block.
    order = {"reroute": 0, "reschedule": 1, "proceed": 2}
    out.sort(key=lambda r: (order.get(r["recommendation_type"], 3), r["block_id"]))
    return out
