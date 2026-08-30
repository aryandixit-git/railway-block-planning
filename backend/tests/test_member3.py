"""
Member 3 test suite — Simulation & corridor comparison (Phase 7A).

DB-free by construction: every test drives the PURE scheduling / metric helpers
(or the deterministic synthetic scenario) so the whole file runs in the venv with
no Postgres and — crucially — no SimPy. The one discrete-event test guards itself
with ``pytest.importorskip("simpy")`` so CI stays green whether or not the DES
extra is installed; when SimPy *is* present it asserts the event loop reproduces
the analytic pass exactly.

Coverage maps to the guarantees Member 3 owns:
  scenario    deterministic + plan-dependent synthetic corridor (offline demo)
  schedule    baseline = one possession per task, no bundling
              optimized = compatible work bundled, criticality-first, forced pinned
  traffic     optimized diverts/waits less than the naive baseline
  metrics     bounded, JSON-safe, and optimized beats baseline on every axis
  contract    run_comparison returns the frozen {baseline, optimized, improvement}
              shape, degrades to the analytic engine when SimPy is missing
  DES         (simpy-only) the SimPy event loop == the analytic closed form
"""
import json

import pytest

from simulation import corridor_sim as cs
from simulation.corridor_sim import (
    Scenario,
    TrackInfo,
    MaintenanceItem,
    TrainRun,
    baseline_schedule,
    build_default_scenario,
    conflicts_in_window,
    metrics_from,
    optimized_schedule,
    run_comparison,
    simulate_analytic,
    trough_start,
)

# The SimMetrics contract the frontend (src/lib/types.ts) consumes.
SIM_METRIC_KEYS = {
    "total_delay_min", "blocks_used", "block_utilization_pct",
    "maintenance_completed", "maintenance_total", "alternate_line_utilization_pct",
    "asset_availability_pct", "bundling_rate", "trains_simulated",
}
PCT_KEYS = {
    "block_utilization_pct", "alternate_line_utilization_pct", "asset_availability_pct",
}


# --------------------------------------------------------------------------- #
# helpers — tiny hand-built scenarios for the pure-logic tests
# --------------------------------------------------------------------------- #
def _mini_scenario(**over):
    """A 2-section corridor: section 1 double-line, section 2 single-line, with a
    bundleable pair on section 1 and one lone task on section 2."""
    tracks = [
        TrackInfo(1, 1, is_double=True, has_alternate=True),
        TrackInfo(2, 1, is_double=True, has_alternate=True),
        TrackInfo(3, 2, is_double=False, has_alternate=False),
    ]
    maint = [
        MaintenanceItem(1, 1, 1, "rail_weld", "TMS", 60, 8.0, "G1", False, False, 0.0),
        MaintenanceItem(2, 1, 1, "signal_relay", "SMMS", 90, 6.0, "G1", False, False, 0.0),
        MaintenanceItem(3, 2, 3, "ohe_insulator", "TDMS", 45, 4.0, None, False, False, 0.0),
    ]
    trains = [
        TrainRun(1, 1, 500.0, 3, "passenger"),   # section 1, mid-day
        TrainRun(2, 2, 520.0, 3, "goods"),        # section 2, mid-day
    ]
    kw = dict(horizon_min=1440.0, tracks=tracks, maintenance=maint, trains=trains)
    kw.update(over)
    return Scenario(**kw)


# --------------------------------------------------------------------------- #
# scenario — deterministic and plan-dependent
# --------------------------------------------------------------------------- #
def test_default_scenario_is_deterministic():
    """Same plan_id -> byte-identical corridor, so a demo re-run reproduces."""
    a, b = build_default_scenario(1), build_default_scenario(1)
    assert [t.arrival_min for t in a.trains] == [t.arrival_min for t in b.trains]
    assert len(a.maintenance) == len(b.maintenance) == 12


def test_default_scenario_varies_by_plan_id():
    """Different plan_ids seed different traffic (so runs don't look canned)."""
    a, b = build_default_scenario(1), build_default_scenario(2)
    assert [t.arrival_min for t in a.trains] != [t.arrival_min for t in b.trains]


def test_default_scenario_has_single_and_double_sections():
    scn = build_default_scenario(1)
    dbl = cs.double_line_map(scn)
    assert any(dbl.values()) and not all(dbl.values())   # a mix, so both paths exercise


# --------------------------------------------------------------------------- #
# schedule construction — baseline vs optimized
# --------------------------------------------------------------------------- #
def test_baseline_is_one_possession_per_task_no_bundling():
    scn = build_default_scenario(1)
    win = baseline_schedule(scn)
    assert len(win) == len(scn.maintenance)              # no merging
    assert all(len(w.members) == 1 for w in win)
    assert all(w.bundle_id is None for w in win)


def test_optimized_bundles_compatible_colocated_work():
    """Tasks sharing (section, compatibility_group) collapse into one possession
    whose SPAN is the longest member (parallel crews) — that is the packing win."""
    scn = _mini_scenario()
    win = optimized_schedule(scn)
    bundle = [w for w in win if len(w.members) >= 2]
    assert len(bundle) == 1
    b = bundle[0]
    assert set(b.members) == {1, 2}
    assert b.span_min == 90            # max(60, 90), not the 150 sum
    assert b.work_min == 150           # but both jobs' work is delivered


def test_optimized_has_fewer_blocks_than_baseline():
    scn = build_default_scenario(1)
    assert len(optimized_schedule(scn)) < len(baseline_schedule(scn))


def test_forced_task_is_pinned_at_its_earliest_window():
    """A locked/near-term commitment is placed at earliest_min, not stacked into
    the trough with everything else."""
    scn = _mini_scenario()
    scn.maintenance[2] = MaintenanceItem(
        3, 2, 3, "ohe_insulator", "TDMS", 45, 4.0, None,
        safety_flagged=False, forced=True, earliest_min=120.0,
    )
    win = optimized_schedule(scn)
    forced = next(w for w in win if 3 in w.members)
    assert forced.forced and forced.start_min == 120.0


def test_optimized_criticality_orders_high_risk_first():
    """Within a section, the higher-criticality unit is scheduled before the lower."""
    scn = _mini_scenario()
    # add a second single-line task on section 2, lower criticality than task 3
    scn.maintenance.append(
        MaintenanceItem(4, 2, 3, "rail_weld", "TMS", 30, 1.0, None, False, False, 0.0)
    )
    win = [w for w in optimized_schedule(scn) if w.section_id == 2]
    starts = {w.members[0]: w.start_min for w in win}
    assert starts[3] < starts[4]        # crit 4.0 before crit 1.0


# --------------------------------------------------------------------------- #
# traffic helpers
# --------------------------------------------------------------------------- #
def test_trough_start_avoids_the_traffic_peak():
    arrivals = [480.0, 485.0, 490.0, 500.0, 510.0]     # tight peak around 08:00
    start = trough_start(arrivals, duration=120.0, horizon_min=1440.0)
    # the chosen window must not straddle the peak
    assert not (start <= 490.0 < start + 120.0)


def test_conflicts_in_window_counts_only_overlapping_trains_on_section():
    scn = _mini_scenario()
    w = cs.Window(1, 1, start_min=490.0, end_min=530.0, members=[1], work_min=60,
                  criticality=8.0, bundle_id=None, forced=False)
    # train 1 is on section 1 at 500 (inside); train 2 is on section 2 (excluded)
    assert conflicts_in_window(scn, w) == 1


# --------------------------------------------------------------------------- #
# metrics — bounded, JSON-safe, optimized wins on every axis
# --------------------------------------------------------------------------- #
def test_metric_dict_has_the_full_contract_and_is_json_safe():
    scn = build_default_scenario(1)
    m = metrics_from(scn, optimized_schedule(scn), simulate_analytic(scn, optimized_schedule(scn)))
    assert SIM_METRIC_KEYS <= set(m)
    json.dumps(m)                                        # must be plain JSON
    for k in PCT_KEYS:
        assert 0.0 <= m[k] <= 100.0                      # percentages stay bounded


def test_optimized_beats_baseline_on_every_axis():
    scn = build_default_scenario(1)
    base = metrics_from(scn, baseline_schedule(scn), simulate_analytic(scn, baseline_schedule(scn)))
    opt = metrics_from(scn, optimized_schedule(scn), simulate_analytic(scn, optimized_schedule(scn)))
    assert opt["total_delay_min"] < base["total_delay_min"]                       # less disruption
    assert opt["blocks_used"] < base["blocks_used"]                               # fewer possessions
    assert opt["block_utilization_pct"] >= base["block_utilization_pct"]          # better packing
    assert opt["asset_availability_pct"] >= base["asset_availability_pct"]        # more risk retired
    assert opt["alternate_line_utilization_pct"] <= base["alternate_line_utilization_pct"]
    assert base["bundling_rate"] == 0.0 and opt["bundling_rate"] > 0.5            # bundling only optimized


# --------------------------------------------------------------------------- #
# run_comparison — the frozen contract
# --------------------------------------------------------------------------- #
def test_run_comparison_shape_and_metric_keys():
    r = run_comparison(1)
    assert set(r) >= {"plan_id", "engine", "note", "baseline", "optimized", "improvement"}
    assert r["plan_id"] == 1
    assert r["engine"] in {"simpy", "analytic"}
    assert SIM_METRIC_KEYS <= set(r["baseline"]) and SIM_METRIC_KEYS <= set(r["optimized"])
    json.dumps(r)                                        # stored in a JSON column + hashed


def test_run_comparison_reports_a_real_improvement():
    imp = run_comparison(1)["improvement"]
    assert imp["delay_saved_min"] > 0
    assert imp["delay_reduction_pct"] > 50               # traffic-aware placement pays off
    assert imp["blocks_saved"] > 0


def test_run_comparison_is_deterministic():
    assert run_comparison(3) == run_comparison(3)


def test_run_comparison_falls_back_to_analytic_without_simpy(monkeypatch):
    """Graceful degradation: if the SimPy pass errors (or the package is missing),
    run_comparison must still return real numbers via the analytic engine."""
    def _boom(*a, **k):
        raise RuntimeError("simpy unavailable")
    monkeypatch.setattr(cs, "simulate_simpy", _boom)
    r = run_comparison(1)
    assert r["engine"] == "analytic"
    assert r["optimized"]["total_delay_min"] < r["baseline"]["total_delay_min"]


def test_run_comparison_accepts_an_injected_scenario():
    """db=None + explicit scenario -> no DB and no synthetic fallback needed."""
    scn = _mini_scenario()
    r = run_comparison(99, scenario=scn)
    assert r["plan_id"] == 99
    assert r["baseline"]["trains_simulated"] == len(scn.trains)


# --------------------------------------------------------------------------- #
# discrete-event path — only when SimPy is actually installed
# --------------------------------------------------------------------------- #
def test_simpy_event_loop_matches_analytic_pass():
    """When SimPy is present, the discrete-event run must reproduce the analytic
    closed form (same delay, same conflict/diversion counts) — they are two
    implementations of one model, so any divergence is a bug."""
    pytest.importorskip("simpy")
    scn = build_default_scenario(1)
    for win in (baseline_schedule(scn), optimized_schedule(scn)):
        a = simulate_analytic(scn, win)
        s = cs.simulate_simpy(scn, win)
        assert abs(a.total_delay_min - s.total_delay_min) < 1.0
        assert a.conflicts == s.conflicts
        assert a.diversions == s.diversions


def test_run_comparison_uses_simpy_when_available():
    pytest.importorskip("simpy")
    assert run_comparison(1)["engine"] == "simpy"
