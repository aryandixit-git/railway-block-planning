/*
  Mock adapters for endpoints the backend does NOT yet expose.

  Member 3 (frontend) owns three views that need data Members 1 & 2 haven't
  surfaced as HTTP endpoints yet:
    • Traffic recommendations  — Member 2's services/traffic_engine.py logic
                                  is implemented but not wired to a router.
    • Audit-log *listing*      — GET /audit/verify exists; a paginated list of
                                  entries does not.
    • Optimized plan detail    — per-task track/time assignments for the
                                  berth-board timeline are inside the optimizer
                                  result but not returned by GET /optimization/{id}.

  Per the runbook's "mock-first, then swap to live" practice, these are served
  from here against the PROPOSED response shapes in types.ts. Every function is
  marked TODO with the exact endpoint to replace it with. Nothing else in the
  app uses mock data — all other views hit the real API.
*/

import { sleep } from "./utils";
import type { AuditEntry, PlanTask, TrafficRecommendation } from "./types";

/** Flip to false in each call site as the real endpoints land. */
export const USING_MOCK = {
  traffic: true, // TODO: replace with GET /traffic/recommendations
  auditLog: true, // TODO: replace with GET /audit/log?limit=&offset=
  planDetail: true, // TODO: fold into GET /optimization/{run_id} (add `plan.tasks`)
} as const;

// --- Traffic recommendations ----------------------------------------------

const TRAFFIC: TrafficRecommendation[] = [
  {
    block_id: 4102,
    section_id: 12,
    section_name: "Ghaziabad–Aligarh",
    corridor_type: "double_line",
    recommendation_type: "reroute",
    affected_train_ids: [12312, 12417, 14055],
    window: { start: isoAt(1, 22, 30), end: isoAt(2, 3, 15) },
    details: {
      reroutes: [
        { train_id: 12312, from_route_id: 71, alternate_route_id: 88 },
        { train_id: 12417, from_route_id: 71, alternate_route_id: 88 },
      ],
      reason:
        "Double-line section: opposite track carries the diverted flow during the 4h45m signalling window. Two priority passenger services rerouted; one goods held.",
    },
  },
  {
    block_id: 4110,
    section_id: 7,
    section_name: "Itarsi–Bhopal (single)",
    corridor_type: "single_line",
    recommendation_type: "reschedule",
    affected_train_ids: [51188, 51189],
    window: { start: isoAt(2, 1, 0), end: isoAt(2, 4, 0) },
    details: {
      suggested_window: { start: isoAt(2, 1, 0), end: isoAt(2, 4, 0), expected_conflicts: 0 },
      reason:
        "Single-line section has no alternate path — block placed in the natural 3h traffic trough (01:00–04:00). Two passenger services shifted rather than rerouted.",
    },
  },
  {
    block_id: 4133,
    section_id: 19,
    section_name: "Kanpur–Tundla",
    corridor_type: "double_line",
    recommendation_type: "proceed",
    affected_train_ids: [],
    window: { start: isoAt(1, 14, 0), end: isoAt(1, 16, 30) },
    details: {
      reason:
        "Off-peak double-line window; opposite track absorbs both directions with headway to spare. No train action required.",
    },
  },
];

export async function getTrafficRecommendations(): Promise<TrafficRecommendation[]> {
  await sleep(360);
  return TRAFFIC;
}

// --- Audit log listing ------------------------------------------------------

const AUDIT: AuditEntry[] = buildAuditChain([
  { actor: "planner.rao", action: "optimization.run", entity: "run:2041" },
  { actor: "system", action: "optimization.completed", entity: "run:2041" },
  { actor: "controller.iyer", action: "simulation.run", entity: "run:2042 plan:2041" },
  { actor: "system", action: "simulation.completed", entity: "run:2042" },
  { actor: "approver.menon", action: "recommendation.viewed", entity: "run:2041" },
  { actor: "approver.menon", action: "approval.mfa_challenge", entity: "run:2041" },
  { actor: "approver.menon", action: "approval.approved", entity: "run:2041" },
]);

export async function getAuditLog(): Promise<AuditEntry[]> {
  await sleep(320);
  return AUDIT;
}

// --- Optimized plan detail (for the berth-board timeline) -------------------

const PLAN_TASKS: PlanTask[] = [
  { task_id: 5001, track_id: 1, asset_type: "rail_weld", source_system: "TDMS", start_min: 60, end_min: 210, forced: true },
  { task_id: 5002, track_id: 1, asset_type: "rail_grinding", source_system: "TDMS", start_min: 210, end_min: 330, in_bundle: true, bundle_id: 1 },
  { task_id: 5003, track_id: 1, asset_type: "ballast", source_system: "TDMS", start_min: 330, end_min: 470, in_bundle: true, bundle_id: 1 },
  { task_id: 5010, track_id: 2, asset_type: "signal_relay", source_system: "SMMS", start_min: 90, end_min: 240, forced: true },
  { task_id: 5011, track_id: 2, asset_type: "axle_counter", source_system: "SMMS", start_min: 240, end_min: 360, in_bundle: true, bundle_id: 2 },
  { task_id: 5020, track_id: 3, asset_type: "ohe_inspection", source_system: "TMS", start_min: 150, end_min: 300 },
  { task_id: 5021, track_id: 3, asset_type: "ohe_tension", source_system: "TMS", start_min: 420, end_min: 540, in_bundle: true, bundle_id: 3 },
  { task_id: 5022, track_id: 3, asset_type: "insulator", source_system: "TMS", start_min: 540, end_min: 620, in_bundle: true, bundle_id: 3 },
  { task_id: 5030, track_id: 4, asset_type: "points_machine", source_system: "SMMS", start_min: 300, end_min: 460 },
];

export async function getPlanTasks(_planId: number): Promise<PlanTask[]> {
  await sleep(300);
  return PLAN_TASKS;
}

// --- helpers ---------------------------------------------------------------

/** ISO timestamp `days` from now at HH:MM local — keeps mock windows fresh. */
function isoAt(days: number, h: number, m: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  d.setHours(h, m, 0, 0);
  return d.toISOString();
}

/**
 * Build a display-only SHA-256-style hash chain so the audit view looks like
 * the real hash-chained log. Uses a tiny synchronous FNV-based expansion — this
 * is cosmetic mock data, not a security primitive.
 */
function buildAuditChain(
  events: { actor: string; action: string; entity: string }[]
): AuditEntry[] {
  let prev: string | null = null;
  const base = Date.now() - events.length * 47_000;
  return events.map((e, i) => {
    const ts = new Date(base + i * 47_000).toISOString();
    const entry_hash = pseudoHash(`${prev ?? ""}|${e.actor}|${e.action}|${e.entity}|${ts}`);
    const row: AuditEntry = {
      id: i + 1,
      actor_id: e.actor,
      action: e.action,
      entity: e.entity,
      timestamp: ts,
      entry_hash,
      prev_hash: prev,
    };
    prev = entry_hash;
    return row;
  });
}

function pseudoHash(s: string): string {
  // 64 hex chars derived from a handful of FNV-1a passes — deterministic,
  // display-only. Not cryptographic.
  let out = "";
  for (let seed = 0; seed < 8; seed++) {
    let h = 0x811c9dc5 ^ (seed * 0x01000193);
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    out += h.toString(16).padStart(8, "0");
  }
  return out;
}
