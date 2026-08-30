"""
Bundling & Compatibility Engine — Member 2 (AI/ML & Optimization), Phase 4.

Finds groups of maintenance tasks that can share a single block window, checked
against the hand-seeded `compatibility_matrix` (a SAFETY claim — Master Plan §7).
Bundling is a HARD constraint: two task types are only ever co-scheduled if the
matrix explicitly says they're compatible. The detector produces *candidate*
bundles; the OR-Tools solver (Phase 6) makes the final call jointly with
scheduling (Solo runbook Phase 4, step 5).

Design notes:
  * The core `detect_bundles(...)` is PURE (plain dicts, stdlib only) so the
    constraint-safety tests run without a database. `detect_bundles_for_db(...)`
    is a thin adapter that builds those dicts from the ORM and delegates.
  * Every emitted bundle is a CLIQUE — all member pairs are mutually compatible
    AND share an overlapping preferred window. A clique (not a mere connected
    component) is what keeps the safety claim intact: it can never merge two
    tasks the matrix forbids just because both happen to touch a third. We
    enumerate the MAXIMAL cliques (Bron–Kerbosch), so every legal bundle is
    offered as a candidate — even overlapping ones (a task may appear in more
    than one candidate); the solver then picks at most one used bundle per task.
  * combined_duration: parallel-compatible members overlap in time -> max();
    if any internal pair is sequential (e.g. traction de-energization first) the
    whole bundle is sequential -> sum(). Conservative by design.
"""
from datetime import datetime
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple


# --------------------------------------------------------------------------- #
# Compatibility matrix helpers
# --------------------------------------------------------------------------- #
def build_compat_lookup(matrix: List[Dict[str, Any]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Symmetric lookup keyed on (type_a, type_b), both orderings inserted."""
    lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in matrix:
        a = str(row["task_type_a"]).lower()
        b = str(row["task_type_b"]).lower()
        entry = {"compatible": bool(row["compatible"]), "conditions": row.get("conditions") or ""}
        lookup[(a, b)] = entry
        lookup[(b, a)] = entry
    return lookup


def _pair_mode(conditions: str) -> str:
    """'parallel' | 'sequential' derived from the matrix condition text."""
    c = (conditions or "").lower()
    if "parallel" in c:
        return "parallel"
    if "sequential" in c:
        return "sequential"
    # Unknown/blank condition -> treat as sequential (safe: never overlaps work).
    return "sequential"


# --------------------------------------------------------------------------- #
# Time-window overlap
# --------------------------------------------------------------------------- #
def _to_dt(v: Any) -> Optional[datetime]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _windows_overlap(wa: Optional[Dict], wb: Optional[Dict]) -> bool:
    """Two preferred_window dicts {start,end} overlap. A missing window means the
    task is time-flexible and therefore overlaps anything."""
    if not wa or not wb:
        return True
    sa, ea = _to_dt(wa.get("start")), _to_dt(wa.get("end"))
    sb, eb = _to_dt(wb.get("start")), _to_dt(wb.get("end"))
    if None in (sa, ea, sb, eb):
        return True
    return sa < eb and sb < ea


def _task_type(task: Dict[str, Any]) -> str:
    return str(task.get("asset_type") or task.get("compatibility_group") or "").lower()


# --------------------------------------------------------------------------- #
# Core detector (pure)
# --------------------------------------------------------------------------- #
def _compatible_pair(t1: Dict, t2: Dict, lookup: Dict) -> Optional[Dict[str, Any]]:
    """Return the matrix entry if t1,t2 may co-schedule (compatible + overlapping
    window), else None."""
    entry = lookup.get((_task_type(t1), _task_type(t2)))
    if not entry or not entry["compatible"]:
        return None
    if not _windows_overlap(t1.get("preferred_window"), t2.get("preferred_window")):
        return None
    return entry


def _maximal_cliques(nodes: List[Any], adj: Dict[Any, set]):
    """Yield every MAXIMAL clique (as a set of node ids) of the graph in `adj`
    (node -> set of neighbours). Bron–Kerbosch with pivoting.

    We enumerate maximal — not greedily-grown — cliques so the detector offers
    the solver EVERY legal candidate bundle. With tasks A–B and B–C compatible
    but A–C not, greedy growth emits only {A,B} and silently drops {B,C}; the
    maximal enumeration offers both. They overlap on B, which is fine: the
    scheduler constrains each task to at most one *used* bundle
    (scheduler.py: `sum(use[bid] for bid in bids) <= 1`), so overlapping
    candidates only widen the solver's choice — they never co-schedule an
    incompatible pair, since a clique has an edge between every member.
    Per-block/section groups are small by construction (a corridor block holds a
    handful of tasks), so worst-case exponential behaviour cannot bite here."""
    def expand(r: set, p: set, x: set):
        if not p and not x:
            yield set(r)
            return
        pivot = max(p | x, key=lambda u: len(p & adj[u]))   # Tomita pivot
        for v in list(p - adj[pivot]):
            yield from expand(r | {v}, p & adj[v], x & adj[v])
            p = p - {v}
            x = x | {v}

    yield from expand(set(), set(nodes), set())


def detect_bundles(
    tasks: List[Dict[str, Any]],
    matrix: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Group co-locatable, compatible tasks into candidate bundles.

    tasks:  dicts with keys task_id, asset_type|compatibility_group, block_id,
            section_id, estimated_duration, preferred_window({start,end})
    matrix: compatibility_matrix rows (task_type_a, task_type_b, compatible, conditions)

    Returns a list of bundle dicts:
        {bundle_id, block_id, section_id, task_ids, asset_types,
         mode: 'parallel'|'sequential', combined_duration, member_durations}
    Only groups of >=2 tasks are returned (singletons aren't "bundles").
    """
    lookup = build_compat_lookup(matrix)

    # Candidates must share a physical window: group by block, fall back to section.
    groups: Dict[Any, List[Dict]] = {}
    for t in tasks:
        key = ("block", t.get("block_id")) if t.get("block_id") else ("section", t.get("section_id"))
        groups.setdefault(key, []).append(t)

    bundles: List[Dict[str, Any]] = []
    bundle_seq = 0

    for (scope, scope_id), members in groups.items():
        if len(members) < 2:
            continue
        by_tid = {m["task_id"]: m for m in members}
        ids = sorted(by_tid)

        # Compatibility graph: an edge iff the pair is matrix-compatible AND their
        # preferred windows overlap. Every clique is therefore a set that is safe
        # to co-schedule on both axes for *every* member pair.
        adj: Dict[Any, set] = {i: set() for i in ids}
        for a, b in combinations(ids, 2):
            if _compatible_pair(by_tid[a], by_tid[b], lookup):
                adj[a].add(b)
                adj[b].add(a)

        # Enumerate MAXIMAL cliques (>=2 members). Sorted for deterministic output.
        clique_id_lists = sorted(
            sorted(clq) for clq in _maximal_cliques(ids, adj) if len(clq) >= 2
        )
        for clique_ids in clique_id_lists:
            clique = [by_tid[i] for i in clique_ids]
            # Bundle is sequential if ANY internal pair is sequential.
            mode = "parallel"
            for a, b in combinations(clique, 2):
                entry = _compatible_pair(a, b, lookup)
                if entry and _pair_mode(entry["conditions"]) == "sequential":
                    mode = "sequential"
                    break
            durations = [int(m["estimated_duration"]) for m in clique]
            combined = max(durations) if mode == "parallel" else sum(durations)
            bundle_seq += 1
            bundles.append({
                "bundle_id": bundle_seq,
                "scope": scope,            # 'block' or 'section' (how members were grouped)
                "block_id": clique[0].get("block_id"),
                "section_id": clique[0].get("section_id"),
                "task_ids": [m["task_id"] for m in clique],
                "asset_types": [_task_type(m) for m in clique],
                "mode": mode,
                "combined_duration": combined,
                "member_durations": {m["task_id"]: int(m["estimated_duration"]) for m in clique},
            })
    return bundles


# --------------------------------------------------------------------------- #
# DB adapter (lazy import so the pure core stays import-light for tests)
# --------------------------------------------------------------------------- #
def detect_bundles_for_db(db, section_ids: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    """Build task/matrix dicts from the ORM and delegate to detect_bundles."""
    from app.models import CompatibilityMatrix, MaintenanceTask  # lazy

    q = db.query(MaintenanceTask)
    if section_ids:
        q = q.filter(MaintenanceTask.section_id.in_(section_ids))
    tasks = [{
        "task_id": t.task_id,
        "asset_type": t.asset_type,
        "compatibility_group": t.compatibility_group,
        "block_id": t.block_id,
        "section_id": t.section_id,
        "estimated_duration": t.estimated_duration,
        "preferred_window": t.preferred_window,
    } for t in q.all()]

    matrix = [{
        "task_type_a": m.task_type_a,
        "task_type_b": m.task_type_b,
        "compatible": m.compatible,
        "conditions": m.conditions,
    } for m in db.query(CompatibilityMatrix).all()]

    return detect_bundles(tasks, matrix)
