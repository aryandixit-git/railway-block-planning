import { Activity, Boxes, GitCommitVertical, Play, Timer, Workflow } from "lucide-react";
import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { MetricCard } from "@/components/MetricCard";
import {
  OccupancyTimeline,
  type BarTone,
  type TimelineItem,
  type TimelineLane,
} from "@/components/OccupancyTimeline";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/input";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { getPlanTasks, USING_MOCK } from "@/lib/mock";
import type { OptimizationResult, PlanTask, SimulationComparison, SourceSystem } from "@/lib/types";
import { cn, fmtDuration, num, shortHash, titleCase } from "@/lib/utils";

const SOURCE_TONE: Record<SourceSystem, BarTone> = { TMS: "rail", SMMS: "blue", TDMS: "steel" };

export function OptimizationResults() {
  const { toast } = useToast();
  const sections = useAsync(() => api.getSections(), []);

  const [horizon, setHorizon] = useState<"weekly" | "monthly">("weekly");
  const [sectionId, setSectionId] = useState("");
  const [lockHours, setLockHours] = useState("48");

  const [optBusy, setOptBusy] = useState(false);
  const [optStatus, setOptStatus] = useState("");
  const [optRun, setOptRun] = useState<OptimizationResult | null>(null);
  const [planTasks, setPlanTasks] = useState<PlanTask[] | null>(null);

  const [simBusy, setSimBusy] = useState(false);
  const [simStatus, setSimStatus] = useState("");
  const [simRun, setSimRun] = useState<OptimizationResult | null>(null);

  async function runOptimization() {
    setOptBusy(true);
    setOptStatus("queued");
    setOptRun(null);
    setSimRun(null);
    setPlanTasks(null);
    try {
      const accepted = await api.startOptimization({
        horizon_type: horizon,
        section_ids: sectionId ? [Number(sectionId)] : null,
        lock_first_hours: Number(lockHours) || 0,
      });
      const result = await api.pollRun(api.getOptimization, accepted.run_id, {
        onTick: (r) => setOptStatus(r.status),
      });
      setOptRun(result);
      if (/fail|error/i.test(result.status)) {
        toast({ title: "Optimization failed", description: `Run ${result.run_id} ended as ${result.status}.`, tone: "error" });
      } else {
        toast({ title: "Optimization complete", description: `Run ${result.run_id} produced a plan.`, tone: "success" });
        try {
          setPlanTasks(await getPlanTasks(result.run_id));
        } catch {
          /* plan detail is best-effort (mock) */
        }
      }
    } catch (err) {
      toast({ title: "Couldn't run optimization", description: errMsg(err), tone: "error" });
    } finally {
      setOptBusy(false);
    }
  }

  async function runSimulation() {
    if (!optRun) return;
    // The simulation endpoint takes a plan_id. Prefer a plan id surfaced in the
    // optimization metrics; fall back to the run id for the demo.
    const planId = Number((optRun.metrics as any)?.plan_id ?? optRun.run_id);
    setSimBusy(true);
    setSimStatus("queued");
    setSimRun(null);
    try {
      const accepted = await api.startSimulation(planId);
      const result = await api.pollRun(api.getSimulation, accepted.run_id, {
        onTick: (r) => setSimStatus(r.status),
      });
      setSimRun(result);
      toast({ title: "Simulation complete", description: "Baseline vs optimized metrics ready.", tone: "success" });
    } catch (err) {
      toast({
        title: "Couldn't run simulation",
        description:
          err instanceof ApiError && err.status === 404
            ? "No persisted plan for that id. Run an optimization that stores a plan first."
            : errMsg(err),
        tone: "error",
      });
    } finally {
      setSimBusy(false);
    }
  }

  const board = useMemo(() => buildPlanBoard(planTasks), [planTasks]);
  const comparison = useMemo(() => extractComparison(simRun), [simRun]);
  const optMetrics = useMemo(() => scalarEntries(optRun?.metrics), [optRun]);

  const sectionOptions = [
    { value: "", label: "All sections" },
    ...(sections.data ?? []).map((s) => ({ value: String(s.section_id), label: s.name })),
  ];

  return (
    <>
      <PageHeader
        eyebrow="Optimization & simulation"
        title="Optimization"
        description="Run the CP-SAT block-plan optimizer over the maintenance backlog, then simulate the resulting plan against a first-come-first-served baseline to quantify the gain."
      />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Run configuration</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Horizon">
              <Select
                options={[
                  { value: "weekly", label: "Weekly" },
                  { value: "monthly", label: "Monthly" },
                ]}
                value={horizon}
                onChange={(e) => setHorizon(e.target.value as "weekly" | "monthly")}
              />
            </Field>
            <Field label="Section scope">
              <Select options={sectionOptions} value={sectionId} onChange={(e) => setSectionId(e.target.value)} />
            </Field>
            <Field label="Lock first (hours)" hint="0–720; protects near-term commitments">
              <Input value={lockHours} onChange={(e) => setLockHours(e.target.value.replace(/\D/g, ""))} inputMode="numeric" />
            </Field>
            <div className="flex items-end">
              <Button className="w-full" onClick={runOptimization} disabled={optBusy}>
                {optBusy ? <Spinner className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                {optBusy ? "Running…" : "Run optimization"}
              </Button>
            </div>
          </div>
          {optBusy ? <StatusLine label="Optimizer" status={optStatus} /> : null}
        </CardContent>
      </Card>

      {optRun && !/fail|error/i.test(optRun.status) ? (
        <Card className="mb-6">
          <CardHeader>
            <div>
              <CardTitle>
                Plan · run <span className="tabular">#{optRun.run_id}</span>
              </CardTitle>
              <p className="mt-0.5 flex items-center gap-1.5 text-sm text-steel">
                <GitCommitVertical className="h-3.5 w-3.5" />
                <span className="tabular" title={optRun.output_hash ?? undefined}>
                  {shortHash(optRun.output_hash)}
                </span>
                · {titleCase(optRun.horizon_type ?? horizon)} horizon
              </p>
            </div>
            <Button variant="secondary" size="sm" onClick={runSimulation} disabled={simBusy}>
              {simBusy ? <Spinner className="h-4 w-4" /> : <Activity className="h-4 w-4" />}
              {simBusy ? "Simulating…" : "Run simulation"}
            </Button>
          </CardHeader>
          <CardContent className="space-y-5">
            {optMetrics.length > 0 ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                {optMetrics.map(([k, v]) => (
                  <div key={k} className="rounded-xl border border-line px-3 py-2.5">
                    <p className="eyebrow">{titleCase(k)}</p>
                    <p className="tabular mt-1 text-lg font-semibold text-ink">{formatMetric(k, v)}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-steel">
                The optimizer returned no scalar metrics for this run. The plan schedule is shown below.
              </p>
            )}

            {board ? (
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <p className="eyebrow">Scheduled windows</p>
                  {USING_MOCK.planDetail ? (
                    <span className="text-[11px] text-steel">
                      schedule preview · fold into <code className="tabular">GET /optimization/{"{run_id}"}</code>
                    </span>
                  ) : null}
                </div>
                <OccupancyTimeline lanes={board.lanes} items={board.items} horizonMin={board.horizonMin} />
                <div className="mt-3 flex flex-wrap gap-3 text-xs text-steel">
                  <LegendChip tone="rail" label="Track (TMS)" />
                  <LegendChip tone="blue" label="Signal (SMMS)" />
                  <LegendChip tone="steel" label="Traction (TDMS)" />
                  <span className="inline-flex items-center gap-1">🔒 locked window</span>
                </div>
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {optRun && /fail|error/i.test(optRun.status) ? (
        <Card className="mb-6">
          <CardContent>
            <p className="text-sm text-signal-red">
              Run #{optRun.run_id} ended as <strong>{optRun.status}</strong>. Check the backend worker
              logs (RQ) for the CP-SAT solve.
            </p>
          </CardContent>
        </Card>
      ) : null}

      {simBusy ? (
        <Card>
          <CardContent>
            <StatusLine label="Simulation" status={simStatus} />
          </CardContent>
        </Card>
      ) : null}

      {comparison ? <ComparisonPanel c={comparison} /> : null}
    </>
  );
}

function ComparisonPanel({ c }: { c: SimulationComparison }) {
  const b = c.baseline;
  const o = c.optimized;

  const delayDelta = deltaOf(o.total_delay_min, b.total_delay_min);
  const utilDelta = deltaOf(o.block_utilization_pct, b.block_utilization_pct);

  const chartData = [
    pctRow("Block util", b.block_utilization_pct, o.block_utilization_pct),
    pctRow("Alt-line use", b.alternate_line_utilization_pct, o.alternate_line_utilization_pct),
    pctRow("Asset avail", b.asset_availability_pct, o.asset_availability_pct),
    pctRow("Bundling", scaleRate(b.bundling_rate), scaleRate(o.bundling_rate)),
  ].filter((r) => r.Baseline != null || r.Optimized != null);

  return (
    <Card className="mt-6">
      <CardHeader>
        <div>
          <CardTitle>Baseline vs optimized</CardTitle>
          <p className="mt-0.5 text-sm text-steel">
            SimPy discrete-event run of both plans over the same synthetic traffic.
          </p>
        </div>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <MetricCard
            label="Total delay"
            value={o.total_delay_min != null ? num(o.total_delay_min) : "—"}
            unit="min"
            icon={Timer}
            delta={delayDelta != null ? { value: delayDelta, suffix: " min", goodWhenNegative: true } : null}
            hint={b.total_delay_min != null ? `baseline ${num(b.total_delay_min)}` : undefined}
          />
          <MetricCard
            label="Blocks used"
            value={o.blocks_used ?? "—"}
            icon={Boxes}
            hint={b.blocks_used != null ? `baseline ${b.blocks_used}` : undefined}
          />
          <MetricCard
            label="Block utilization"
            value={o.block_utilization_pct != null ? o.block_utilization_pct.toFixed(1) : "—"}
            unit="%"
            icon={Workflow}
            delta={utilDelta != null ? { value: utilDelta, suffix: " pp" } : null}
          />
          <MetricCard
            label="Maintenance done"
            value={
              o.maintenance_completed != null
                ? `${o.maintenance_completed}${o.maintenance_total != null ? ` / ${o.maintenance_total}` : ""}`
                : "—"
            }
            icon={Activity}
          />
        </div>

        {chartData.length > 0 ? (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 8, bottom: 4, left: -12 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#D9E1EA" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 12, fill: "#33475B" }} tickLine={false} axisLine={{ stroke: "#D9E1EA" }} />
                <YAxis unit="%" domain={[0, 100]} tick={{ fontSize: 12, fill: "#33475B" }} tickLine={false} axisLine={false} />
                <Tooltip
                  contentStyle={{ borderRadius: 12, border: "1px solid #D9E1EA", fontSize: 12 }}
                  formatter={(v: number) => [`${v?.toFixed?.(1) ?? v}%`, ""]}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Baseline" fill="#94A3B8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Optimized" fill="#0E7C86" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : null}

        {c.note ? <p className="text-xs text-steel">{c.note}</p> : null}
      </CardContent>
    </Card>
  );
}

// --- helpers ---------------------------------------------------------------

function StatusLine({ label, status }: { label: string; status: string }) {
  return (
    <div className="mt-3 flex items-center gap-2 text-sm text-steel">
      <Spinner className="h-4 w-4 text-rail" />
      <span>
        {label}: <span className="tabular text-ink">{status || "starting"}</span>… polling for
        completion.
      </span>
    </div>
  );
}

function LegendChip({ tone, label }: { tone: BarTone; label: string }) {
  const bg =
    tone === "rail" ? "bg-rail" : tone === "blue" ? "bg-signal-blue" : tone === "steel" ? "bg-steel" : "bg-signal-amber";
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("h-2.5 w-2.5 rounded-sm", bg)} />
      {label}
    </span>
  );
}

function buildPlanBoard(tasks: PlanTask[] | null) {
  if (!tasks || tasks.length === 0) return null;
  const horizonMin = Math.max(60, ...tasks.map((t) => t.end_min));
  const trackIds = Array.from(new Set(tasks.map((t) => t.track_id))).sort((a, b) => a - b);
  const lanes: TimelineLane[] = trackIds.map((id) => ({ id, label: `Track ${id}` }));
  const items: TimelineItem[] = tasks.map((t) => ({
    laneId: t.track_id,
    startMin: t.start_min,
    endMin: t.end_min,
    label: `#${t.task_id}`,
    tone: t.source_system ? SOURCE_TONE[t.source_system] : "rail",
    forced: t.forced,
    bundleId: t.bundle_id,
    detail: [t.asset_type && titleCase(t.asset_type), t.in_bundle && "bundled", t.forced && "locked"]
      .filter(Boolean)
      .join(" · "),
  }));
  return { lanes, items, horizonMin };
}

function extractComparison(run: OptimizationResult | null): SimulationComparison | null {
  const m = run?.metrics as SimulationComparison | undefined;
  if (!m || typeof m !== "object") return null;
  if (!("baseline" in m) || !("optimized" in m)) return null;
  return m;
}

function scalarEntries(metrics: Record<string, unknown> | null | undefined): [string, number | string][] {
  if (!metrics) return [];
  // A simulation comparison isn't a flat metric grid — skip it here.
  if ("baseline" in metrics && "optimized" in metrics) return [];
  return Object.entries(metrics).filter(
    ([, v]) => typeof v === "number" || typeof v === "string"
  ) as [string, number | string][];
}

function formatMetric(key: string, v: number | string): string {
  if (typeof v === "string") return v;
  if (/pct|percent|rate|util/i.test(key)) return `${v.toFixed(1)}${v <= 1 ? "" : "%"}`;
  if (/min|duration|delay/i.test(key)) return fmtDuration(v);
  return num(v, 2);
}

function deltaOf(opt?: number | null, base?: number | null): number | null {
  if (opt == null || base == null) return null;
  return Math.round((opt - base) * 10) / 10;
}

function scaleRate(v?: number | null): number | null {
  if (v == null) return null;
  return v <= 1 ? v * 100 : v;
}

function pctRow(name: string, baseline?: number | null, optimized?: number | null) {
  return { name, Baseline: baseline ?? null, Optimized: optimized ?? null };
}

function errMsg(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) return "Can't reach the API. Is the backend running on :8000?";
    if (err.status === 403) return "Your role can't run this action.";
    if (err.status === 429) return "Rate limited — wait a moment and try again.";
    return typeof err.detail === "string" ? err.detail : `Request failed (HTTP ${err.status}).`;
  }
  return err instanceof Error ? err.message : "Unexpected error.";
}
