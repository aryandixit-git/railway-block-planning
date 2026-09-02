/*
  TypeScript mirror of backend/app/schemas.py — the frozen API contract.
  Keep these shapes in sync with the Pydantic models. Where an enum's exact
  serialized value is uncertain (SQLAlchemy/Pydantic can emit name vs value),
  the field is typed as `string` and normalized in utils.ts rather than guessed.
*/

export type Role = "engineer" | "planner" | "controller" | "approver" | "auditor";
export type SourceSystem = "TMS" | "SMMS" | "TDMS";
export type TrainCategory = "passenger" | "goods";
export type HorizonType = "weekly" | "monthly";
export type ResourceType = "crew" | "equipment";

export interface User {
  id: number;
  username: string;
  role: Role;
  department: string | null;
  mfa_enabled: boolean;
}

export interface GeoLineString {
  type: "LineString";
  coordinates: [number, number][]; // [lon, lat] pairs (GeoJSON order)
}

export interface Section {
  section_id: number;
  name: string;
  geometry?: GeoLineString | null;
}

export interface Block {
  block_id: number;
  track_id: number;
  start_time: string | null;
  end_time: string | null;
  availability_status: string;
}

export interface Train {
  train_id: number;
  train_category: TrainCategory;
  type: string | null;
  priority: number;
}

export interface RouteInfo {
  route_id: number;
  corridor_type: string; // "single_line" | "double_line" (normalized in utils)
}

export interface ResourceInfo {
  resource_id: number;
  type: ResourceType;
  availability: unknown;
}

/** One factor's contribution inside a criticality breakdown. */
export interface FactorContribution {
  contribution: number;
  weight?: number;
  value?: number | string | boolean | null;
  detail?: string;
}

/** criticality_breakdown JSON persisted by services/criticality_scoring.py. */
export interface CriticalityBreakdown {
  base_score?: number;
  safety_class?: FactorContribution;
  urgency?: FactorContribution;
  availability_impact?: FactorContribution;
  ml_correction?: FactorContribution;
  [k: string]: FactorContribution | number | undefined;
}

export interface MaintenanceTask {
  task_id: number;
  source_system: SourceSystem;
  asset_type: string;
  section_id: number;
  block_id: number | null;
  submitted_priority: number;
  computed_criticality_score: number | null;
  criticality_breakdown: CriticalityBreakdown | null;
  estimated_duration: number;
  overdue_days: number;
  safety_constraints: Record<string, unknown> | null;
  compatibility_group: string | null;
  status: string;
}

export interface MaintenanceCreate {
  source_system: SourceSystem;
  asset_type: string;
  section_id: number;
  block_id?: number | null;
  submitted_priority?: number;
  estimated_duration: number;
  overdue_days?: number;
  required_resources?: Record<string, unknown> | null;
  preferred_window?: Record<string, unknown> | null;
  dependencies?: number[] | null;
  safety_constraints?: Record<string, unknown> | null;
  compatibility_group?: string | null;
}

export interface RunAccepted {
  run_id: number;
  status: string;
}

export interface OptimizationResult {
  run_id: number;
  status: string;
  horizon_type: HorizonType | null;
  output_hash: string | null;
  metrics: Record<string, unknown> | null;
  created_at: string;
}

/** Per-variant simulation metrics — every value produced live by SimPy. */
export interface SimMetrics {
  total_delay_min: number | null;
  blocks_used: number | null;
  block_utilization_pct: number | null;
  maintenance_completed?: number | null;
  maintenance_total?: number | null;
  alternate_line_utilization_pct?: number | null;
  asset_availability_pct?: number | null;
  bundling_rate?: number | null;
  trains_simulated?: number | null;
  [k: string]: number | null | undefined;
}

export interface SimulationComparison {
  plan_id?: number;
  note?: string;
  baseline: SimMetrics;
  optimized: SimMetrics;
  improvement?: Record<string, number | null>;
  [k: string]: unknown;
}

export type Decision = "approve" | "modify" | "reject";

export interface ApprovalDecision {
  decision: Decision;
  note?: string | null;
  mfa_code?: string | null;
  expected_output_hash?: string | null;
}

// --- Traffic response, audit log, and optimized plan detail -----------------
// All three are now served live: GET /traffic/recommendations (Member 2's
// traffic engine), GET /audit/log (the hash-chained audit listing), and the
// per-task plan detail, which rides along inside GET /optimization/{run_id}'s
// metrics.schedule. No mock adapters remain.

export type TrafficResponseType = "reroute" | "reschedule" | "proceed";

export interface TrafficRecommendation {
  block_id: number;
  section_id: number;
  section_name?: string;
  corridor_type: string;
  recommendation_type: TrafficResponseType;
  affected_train_ids: number[];
  window: { start: string | null; end: string | null };
  details: {
    reroutes?: { train_id: number; from_route_id: number; alternate_route_id: number }[];
    suggested_window?: { start: string | null; end: string | null; expected_conflicts?: number };
    reason?: string;
  };
}

export interface AuditEntry {
  id: number;
  actor_id: string;
  action: string;
  entity: string;
  timestamp: string;
  entry_hash: string;
  prev_hash: string | null;
}

/** A single scheduled slot in an optimized plan (from metrics.schedule). */
export interface PlanTask {
  task_id: number;
  track_id: number;
  asset_type?: string;
  source_system?: SourceSystem;
  start_min: number;
  end_min: number;
  in_bundle?: boolean;
  bundle_id?: number | null;
  forced?: boolean;
  /** The injected emergency possession (sentinel task_id -1) for a what-if run. */
  emergency?: boolean;
}

/** An unplanned disturbance for event-triggered re-optimization (Master Plan §6). */
export interface EmergencyEvent {
  section_id: number;
  asset_type?: string;
  estimated_duration?: number;
  crew?: number;
  note?: string;
}
