/*
  Shared, pure helpers for turning an optimization run's `metrics.schedule`
  (served verbatim by GET /optimization/{run_id}) into the berth-board model the
  OccupancyTimeline renders. Extracted from OptimizationResults so the What-if /
  re-optimization page reuses exactly the same plan-detail derivation — no mock
  adapter, no second endpoint.
*/
import type { BarTone, TimelineItem, TimelineLane } from "@/components/OccupancyTimeline";
import type { PlanTask, SourceSystem } from "@/lib/types";
import { titleCase } from "@/lib/utils";

/**
 * Asset-window colour by source system — the single source of truth for both the
 * optimizer's plan board and the what-if repaired board, so the same asset type
 * is the same colour on both pages.
 */
export const SOURCE_TONE: Record<SourceSystem, BarTone> = { TMS: "rail", SMMS: "green", TDMS: "secondary" };

/**
 * Derive the berth-board plan tasks from the optimizer's own output. The solver
 * persists a per-task `schedule` inside run.metrics (each row enriched with
 * asset_type / source_system / forced / emergency by optimization/scheduler.py),
 * so plan detail comes straight from GET /optimization/{run_id} — no extra
 * endpoint. Rows without a numeric task_id/track_id are skipped defensively.
 */
export function planTasksFromMetrics(metrics: Record<string, unknown> | null | undefined): PlanTask[] {
  const rows = (metrics as { schedule?: unknown } | null | undefined)?.schedule;
  if (!Array.isArray(rows)) return [];
  return rows.flatMap((r) => {
    if (!r || typeof r !== "object") return [];
    const row = r as Record<string, unknown>;
    if (typeof row.task_id !== "number" || typeof row.track_id !== "number") return [];
    if (typeof row.start_min !== "number" || typeof row.end_min !== "number") return [];
    return [
      {
        task_id: row.task_id,
        track_id: row.track_id,
        start_min: row.start_min,
        end_min: row.end_min,
        asset_type: typeof row.asset_type === "string" ? row.asset_type : undefined,
        source_system:
          row.source_system === "TMS" || row.source_system === "SMMS" || row.source_system === "TDMS"
            ? (row.source_system as SourceSystem)
            : undefined,
        in_bundle: typeof row.in_bundle === "boolean" ? row.in_bundle : undefined,
        bundle_id: typeof row.bundle_id === "number" ? row.bundle_id : null,
        forced: typeof row.forced === "boolean" ? row.forced : undefined,
        emergency: typeof row.emergency === "boolean" ? row.emergency : undefined,
      },
    ];
  });
}

/** Group plan tasks into timeline lanes (one per track) + placed items. */
export function buildPlanBoard(tasks: PlanTask[] | null) {
  if (!tasks || tasks.length === 0) return null;
  const horizonMin = Math.max(60, ...tasks.map((t) => t.end_min));
  const trackIds = Array.from(new Set(tasks.map((t) => t.track_id))).sort((a, b) => a - b);
  const lanes: TimelineLane[] = trackIds.map((id) => ({ id, label: `Track ${id}` }));
  const items: TimelineItem[] = tasks.map((t) => ({
    laneId: t.track_id,
    startMin: t.start_min,
    endMin: t.end_min,
    // The injected emergency possession carries a sentinel id (-1); show it as a
    // labelled, amber, forced bar instead of "#-1".
    label: t.emergency ? "Emergency" : `#${t.task_id}`,
    tone: t.emergency ? "amber" : t.source_system ? SOURCE_TONE[t.source_system] : "rail",
    forced: t.forced,
    bundleId: t.bundle_id,
    detail: t.emergency
      ? [t.asset_type && titleCase(t.asset_type), "forced"].filter(Boolean).join(" · ")
      : [t.asset_type && titleCase(t.asset_type), t.in_bundle && "bundled", t.forced && "locked"]
          .filter(Boolean)
          .join(" · "),
  }));
  return { lanes, items, horizonMin };
}
