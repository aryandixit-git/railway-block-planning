import { Activity, AlertTriangle, Boxes, GitCommitVertical, Play, Timer, Workflow, BrainCircuit, Target, CheckCircle2 } from"lucide-react";
import { useMemo, useState } from"react";
import {
 Bar,
 BarChart,
 CartesianGrid,
 Legend,
 ResponsiveContainer,
 Tooltip,
 XAxis,
 YAxis,
} from"recharts";
import { MetricCard } from"@/components/MetricCard";
import {
 OccupancyTimeline,
 TONE_SWATCH,
 type BarTone,
 type TimelineItem,
 type TimelineLane,
} from"@/components/OccupancyTimeline";
import { PageHeader } from"@/components/PageHeader";
import { RoleNotice } from"@/components/RoleNotice";
import { Button } from"@/components/ui/button";
import { Card, CardContent } from"@/components/ui/card";
import { Field } from"@/components/ui/input";
import { Input } from"@/components/ui/input";
import { Select } from"@/components/ui/select";
import { Spinner } from"@/components/ui/spinner";
import { useToast } from"@/components/ui/toast";
import * as api from"@/lib/api";
import { ApiError } from"@/lib/api";
import { useAuth } from"@/lib/auth";
import { useAsync } from"@/lib/hooks";
import { SOURCE_TONE } from"@/lib/plan";
import type { OptimizationResult, PlanTask, SimulationComparison, SourceSystem } from"@/lib/types";
import { cn, fmtDuration, num, shortHash, titleCase } from"@/lib/utils";

export function OptimizationResults() {
 const { toast } = useToast();
 const { hasRole } = useAuth();
 const sections = useAsync(() => api.getSections(), []);
 // Mirrors require_role(planner, controller) on POST /optimization/run and
 // POST /simulation/run. The approver reviews plans, it doesn't produce them.
 const canRun = hasRole("planner","controller");

 const [horizon, setHorizon] = useState<"weekly"|"monthly">("weekly");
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
    toast({ title:"Optimization failed", description: `Run ${result.run_id} ended as ${result.status}.`, tone:"error"});
   } else {
    toast({ title:"Optimization complete", description: `Run ${result.run_id} produced a plan.`, tone:"success"});
    setPlanTasks(planTasksFromMetrics(result.metrics));
   }
  } catch (err) {
   toast({ title:"Couldn't run optimization", description: errMsg(err), tone:"error"});
  } finally {
   setOptBusy(false);
  }
 }

 async function runSimulation() {
  if (!optRun) return;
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
   toast({ title:"Simulation complete", description:"Baseline vs optimized metrics ready.", tone:"success"});
  } catch (err) {
   toast({
    title:"Couldn't run simulation",
    description: errMsg(err),
    tone:"error",
   });
  } finally {
   setSimBusy(false);
  }
 }

 const board = useMemo(() => buildPlanBoard(planTasks), [planTasks]);
 const comparison = useMemo(() => extractComparison(simRun), [simRun]);
 const optMetrics = useMemo(() => scalarEntries(optRun?.metrics), [optRun]);
 // Content fingerprint of the plan itself (see the header below for why it is not
 // output_hash). Older runs solved before the solver emitted it have none.
 const planHash = useMemo(() => {
  const v = (optRun?.metrics as Record<string, unknown> | null | undefined)?.plan_hash;
  return typeof v ==="string"? v : null;
 }, [optRun]);

 const sectionOptions = [
  { value:"", label:"All sections"},
  ...(sections.data ?? []).map((s) => ({ value: String(s.section_id), label: s.name })),
 ];

 return (
  <>
   <PageHeader
    eyebrow="AI Optimization Engine"
    title="Block Planning"
    description="Run the Google OR-Tools CP-SAT constraint solver over the maintenance backlog to generate mathematically optimal schedules."
   />

   <RoleNotice allowed={["planner","controller"]} action="running the solver or a simulation"/>

   <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
    
    {/* Explainability Panel */}
    <div className="lg:col-span-1">
     <div className="panel p-5 h-full border-primary/20 bg-gradient-to-br from-surface to-slate-200/50 dark:to-slate-900/50">
      <div className="flex items-center gap-2 mb-4">
       <BrainCircuit className="h-5 w-5 text-on-primary-fixed"/>
       <h3 className="font-semibold text-slate-800 dark:text-slate-100">Solver Strategy</h3>
      </div>
      <p className="text-sm text-slate-600 dark:text-slate-400 mb-5 leading-relaxed">
       The CP-SAT engine dynamically balances three competing constraints to find the optimal global schedule:
      </p>
      <div className="space-y-4">
       <div className="flex gap-3">
        <Target className="h-5 w-5 text-primary shrink-0 mt-0.5"/>
        <div>
         <p className="text-sm font-semibold text-slate-800 dark:text-slate-200">1. Maximizing Throughput</p>
         <p className="text-xs text-slate-500 dark:text-slate-400">Clearing the highest-criticality tasks (Safety & Urgency first).</p>
        </div>
       </div>
       <div className="flex gap-3">
        <Timer className="h-5 w-5 text-warning-impact shrink-0 mt-0.5"/>
        <div>
         <p className="text-sm font-semibold text-slate-800 dark:text-slate-200">2. Minimizing Delay Impact</p>
         <p className="text-xs text-slate-500 dark:text-slate-400">Avoiding consecutive blocks that would cascade traffic delays.</p>
        </div>
       </div>
       <div className="flex gap-3">
        <Boxes className="h-5 w-5 text-success-optimized shrink-0 mt-0.5"/>
        <div>
         <p className="text-sm font-semibold text-slate-800 dark:text-slate-200">3. Bundling Efficiency</p>
         <p className="text-xs text-slate-500 dark:text-slate-400">Grouping co-located Track, Signal, and Traction work together.</p>
        </div>
       </div>
      </div>
     </div>
    </div>

    {/* Run Configuration */}
    <div className="lg:col-span-2">
     <div className="panel p-5 h-full flex flex-col justify-between">
      <div>
       <h3 className="font-semibold text-slate-800 dark:text-slate-100 mb-4">Run Configuration</h3>
       <div className="grid gap-4 sm:grid-cols-3 mb-6">
        <Field label="Horizon">
         <Select
          options={[{ value:"weekly", label:"Weekly"}, { value:"monthly", label:"Monthly"}]}
          value={horizon}
          onChange={(e) => setHorizon(e.target.value as"weekly"|"monthly")}
         />
        </Field>
        <Field label="Section scope">
         <Select options={sectionOptions} value={sectionId} onChange={(e) => setSectionId(e.target.value)} />
        </Field>
        <Field label="Lock first (hours)"hint="Protects near-term commitments">
         <Input value={lockHours} onChange={(e) => setLockHours(e.target.value.replace(/\D/g,""))} inputMode="numeric"/>
        </Field>
       </div>
      </div>
      
      <div className="mt-auto">
       <Button className="w-full bg-primary hover:bg-primary-fixed text-on-primary hover:text-on-primary-fixed shadow-glow font-bold"onClick={runOptimization} disabled={optBusy || !canRun} title={canRun ? undefined :"Planner or controller role required"}>
        {optBusy ? <Spinner className="h-4 w-4"/> : <Play className="h-4 w-4"/>}
        {optBusy ?"Engine Running…":"Execute AI Optimization"}
       </Button>
       {optBusy ? <StatusLine label="CP-SAT Solver"status={optStatus} /> : null}
      </div>
     </div>
    </div>

   </div>

   {optRun && !/fail|error/i.test(optRun.status) ? (
    <div className="panel p-5 mb-6">
     <div className="flex items-center justify-between mb-5">
      <div>
       <h3 className="text-lg font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2">
        <CheckCircle2 className="h-5 w-5 text-success-optimized"/>
        Optimized Plan Generated
       </h3>
       <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-600 dark:text-slate-400">
        <GitCommitVertical className="h-3.5 w-3.5"/>
        {/* Identify the run by its PLAN fingerprint, not by output_hash. output_hash
            covers the whole solve output including per-run timings and branch counts,
            so two runs of identical inputs that produced the identical plan showed two
            different hashes here — which reads as churn. metrics.plan_hash covers only
            what the plan IS (task → track → minute → bundle), so it is stable across
            re-runs and changes exactly when the plan does. */}
        <span className="tabular text-primary"title={planHash ? `plan ${planHash}\noutput ${optRun.output_hash ?? "—"}` : (optRun.output_hash ?? undefined)}>
         Run #{optRun.run_id} (plan {shortHash(planHash ?? optRun.output_hash)})
        </span>
        · {titleCase(optRun.horizon_type ?? horizon)} horizon
       </p>
      </div>
      <Button variant="secondary"size="sm"onClick={runSimulation} disabled={simBusy || !canRun} title={canRun ? undefined :"Planner or controller role required"} className="bg-slate-200 text-slate-800 border-slate-300 hover:bg-slate-300 hover:text-black dark:bg-slate-800 dark:text-slate-200 dark:border-slate-600 dark:hover:bg-slate-700 dark:hover:text-white border">
       {simBusy ? <Spinner className="h-4 w-4"/> : <Activity className="h-4 w-4"/>}
       {simBusy ?"Simulating Traffic…":"Run Traffic Simulation"}
      </Button>
     </div>

     {/* Reproducibility. The solver reports whether phase 1 PROVED plan quality or
         was cut off by the wall-clock guard; only the latter makes a re-run of the
         same input return a different plan. Saying so here is the difference between
         a known limit and the "it reshuffles every time" bug. */}
     {(optRun.metrics as Record<string, unknown> | null)?.reproducible === false ? (
      <div className="mb-5 flex items-start gap-2 rounded-xl border border-warning-impact/40 bg-warning-impact/10 px-4 py-3 text-sm text-slate-700 dark:text-slate-200">
       <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning-impact"/>
       <span>
        This plan is a good incumbent, not a proven optimum — the search hit its time
        guard before finishing, so re-running the same inputs can return a different
        plan. Narrow the section scope or shorten the horizon to get a reproducible run.
       </span>
      </div>
     ) : null}

     <div className="space-y-6">
      {optMetrics.length > 0 ? (
       <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {optMetrics.map(([k, v]) => (
         <div key={k} className="rounded-xl border border-outline-variant/40 bg-slate-100/40 dark:bg-slate-800/40 px-4 py-3">
          <p className="eyebrow text-slate-500 dark:text-slate-400">{titleCase(k)}</p>
          <p className="tabular mt-1 text-2xl font-bold text-primary">{formatMetric(k, v)}</p>
         </div>
        ))}
       </div>
      ) : (
       <p className="text-sm text-slate-500 dark:text-slate-400">
        The optimizer returned no scalar metrics for this run. The plan schedule is shown below.
       </p>
      )}

      {board ? (
       <div className="rounded-xl border border-outline-variant/40 bg-slate-100/80 dark:bg-slate-900/80 p-4">
        <div className="mb-4 flex items-center justify-between">
         <p className="eyebrow text-slate-600 dark:text-slate-300">Scheduled Asset Windows</p>
        </div>
        <OccupancyTimeline
         lanes={board.lanes}
         items={board.items}
         horizonMin={board.horizonMin}
         lockMin={Number((optRun.metrics as any)?.lock_min ?? 0) || 0}
        />
        <div className="mt-4 flex flex-wrap gap-4 text-xs font-medium text-slate-600 dark:text-slate-400">
         <LegendChip tone="rail"label="Track (TMS)"/>
         <LegendChip tone="green"label="Signal (SMMS)"/>
         <LegendChip tone="secondary"label="Traction (TDMS)"/>
         <span className="inline-flex items-center gap-1.5"><span className="text-warning-impact">🔒</span> must schedule (safety / overdue)</span>
         <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-6 rounded-sm bg-slate-400/30 ring-1 ring-inset ring-slate-400/40"/> frozen near term (lock)</span>
        </div>
       </div>
      ) : null}
     </div>
    </div>
   ) : null}

   {optRun && /fail|error/i.test(optRun.status) ? (
    <Card className="mb-6 border-signal-red/30 bg-safety-critical/10">
     <CardContent className="pt-6">
      <p className="text-sm font-semibold text-safety-critical">
       Run #{optRun.run_id} ended as {optRun.status}. Check the backend worker logs.
      </p>
     </CardContent>
    </Card>
   ) : null}

   {simBusy ? (
    <div className="panel p-5 mt-6 border-primary/40 bg-primary/5 animate-pulse">
     <StatusLine label="SimPy Discrete-Event Simulation"status={simStatus} />
    </div>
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
  <div className="panel p-5 mt-6 border-signal-green/30 bg-gradient-to-b from-signal-green/5 to-transparent">
   <div className="mb-5">
    <h3 className="text-lg font-semibold text-slate-800 dark:text-slate-100">Baseline vs AI-Optimized Performance</h3>
    <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
     SimPy discrete-event simulation quantifies the operational gain of the CP-SAT plan versus a manual first-come-first-served approach.
    </p>
   </div>
   
   <div className="space-y-6">
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
     <MetricCard
      label="Total traffic delay"
      value={o.total_delay_min != null ? num(o.total_delay_min) :"—"}
      unit="min"
      icon={Timer}
      delta={delayDelta != null ? { value: delayDelta, suffix:"min", goodWhenNegative: true } : null}
      hint={b.total_delay_min != null ? `baseline ${num(b.total_delay_min)}` : undefined}
     />
     <MetricCard
      label="Blocks used"
      value={o.blocks_used ??"—"}
      icon={Boxes}
      hint={b.blocks_used != null ? `baseline ${b.blocks_used}` : undefined}
     />
     <MetricCard
      label="Block utilization"
      value={o.block_utilization_pct != null ? o.block_utilization_pct.toFixed(1) :"—"}
      unit="%"
      icon={Workflow}
      delta={utilDelta != null ? { value: utilDelta, suffix:"pp"} : null}
     />
     <MetricCard
      label="Maintenance cleared"
      value={
       o.maintenance_completed != null
        ? `${o.maintenance_completed}${o.maintenance_total != null ? ` / ${o.maintenance_total}` :""}`
        :"—"
      }
      icon={Activity}
     />
    </div>

    {chartData.length > 0 ? (
     <div className="h-72 w-full rounded-xl border border-outline-variant/40 bg-slate-50/60 dark:bg-slate-900/60 p-4">
      <ResponsiveContainer width="100%"height="100%">
       <BarChart data={chartData} margin={{ top: 8, right: 8, bottom: 4, left: -12 }}>
        <CartesianGrid strokeDasharray="3 3"stroke="rgba(148, 163, 184, 0.1)"vertical={false} />
        <XAxis dataKey="name"tick={{ fontSize: 12, fill:"#94A3B8"}} tickLine={false} axisLine={{ stroke:"rgba(148, 163, 184, 0.2)"}} />
        <YAxis unit="%"domain={[0, 100]} tick={{ fontSize: 12, fill:"#94A3B8"}} tickLine={false} axisLine={false} />
        <Tooltip
         contentStyle={{ borderRadius: 12, backgroundColor:"#0B1120", border:"1px solid rgba(148, 163, 184, 0.2)", fontSize: 12, color:"#E2E8F0"}}
         formatter={(v: number) => [`${v?.toFixed?.(1) ?? v}%`,""]}
        />
        <Legend wrapperStyle={{ fontSize: 13, paddingTop:"10px", color:"#E2E8F0"}} />
        <Bar dataKey="Baseline"fill="#33475B"radius={[4, 4, 0, 0]} />
        <Bar dataKey="Optimized"fill="#06B6D4"radius={[4, 4, 0, 0]} />
       </BarChart>
      </ResponsiveContainer>
     </div>
    ) : null}

    {c.note ? <p className="text-xs text-primary">{c.note}</p> : null}
   </div>
  </div>
 );
}

// --- helpers ---------------------------------------------------------------

function planTasksFromMetrics(metrics: Record<string, unknown> | null | undefined): PlanTask[] {
 const rows = (metrics as { schedule?: unknown } | null | undefined)?.schedule;
 if (!Array.isArray(rows)) return [];
 return rows.flatMap((r) => {
  if (!r || typeof r !=="object") return [];
  const row = r as Record<string, unknown>;
  if (typeof row.task_id !=="number"|| typeof row.track_id !=="number") return [];
  if (typeof row.start_min !=="number"|| typeof row.end_min !=="number") return [];
  return [
   {
    task_id: row.task_id,
    track_id: row.track_id,
    start_min: row.start_min,
    end_min: row.end_min,
    asset_type: typeof row.asset_type ==="string"? row.asset_type : undefined,
    source_system:
     row.source_system ==="TMS"|| row.source_system ==="SMMS"|| row.source_system ==="TDMS"
      ? (row.source_system as SourceSystem)
      : undefined,
    in_bundle: typeof row.in_bundle ==="boolean"? row.in_bundle : undefined,
    bundle_id: typeof row.bundle_id ==="number"? row.bundle_id : null,
    forced: typeof row.forced ==="boolean"? row.forced : undefined,
   },
  ];
 });
}

function StatusLine({ label, status }: { label: string; status: string }) {
 return (
  <div className="mt-3 flex items-center gap-3 text-sm text-slate-600 dark:text-slate-300">
   <Spinner className="h-5 w-5 text-primary"/>
   <span>
    <strong className="text-black dark:text-white">{label}</strong>: <span className="tabular text-primary">{status ||"starting"}</span>…
   </span>
  </div>
 );
}

function LegendChip({ tone, label }: { tone: BarTone; label: string }) {
 return (
  <span className="inline-flex items-center gap-1.5">
   <span className={cn("h-3 w-3 rounded-sm", TONE_SWATCH[tone])} />
   {label}
  </span>
 );
}

function buildPlanBoard(tasks: PlanTask[] | null) {
 if (!tasks || tasks.length === 0) return null;
 
 const rawHorizon = Math.max(60, ...tasks.map((t) => t.end_min));
 // Round up to the next 24h (1440 min) to give breathing room at the end of the timeline
 const horizonMin = Math.ceil(rawHorizon / 1440) * 1440; 
 
 const trackIds = Array.from(new Set(tasks.map((t) => t.track_id))).sort((a, b) => a - b);
 const lanes: TimelineLane[] = trackIds.map((id) => ({ id, label: `Track ${id}` }));
 
 // Group tasks that occupy the exact same window on the same track (bundles)
 const grouped = new Map<string, PlanTask[]>();
 for (const t of tasks) {
  const key = `${t.track_id}-${t.start_min}-${t.end_min}`;
  if (!grouped.has(key)) grouped.set(key, []);
  grouped.get(key)!.push(t);
 }

 const items: TimelineItem[] = [];
 for (const group of grouped.values()) {
  const primary = group[0];
  const isBundle = group.length > 1;
  const labels = group.map((t) => `#${t.task_id}`).join(",");
  items.push({
   laneId: primary.track_id,
   startMin: primary.start_min,
   endMin: primary.end_min,
   label: isBundle ? `Bundle (${group.length})` : `#${primary.task_id}`,
   tone: isBundle ?"blue": primary.source_system ? SOURCE_TONE[primary.source_system] :"rail",
   forced: group.some((t) => t.forced),
   bundleId: primary.bundle_id,
   detail: isBundle
    ? `${group.length} tasks co-scheduled: ${labels}`
    : [primary.asset_type && titleCase(primary.asset_type), primary.forced &&"locked"]
      .filter(Boolean)
      .join("·"),
  });
 }

 return { lanes, items, horizonMin };
}

function extractComparison(run: OptimizationResult | null): SimulationComparison | null {
 const m = run?.metrics as SimulationComparison | undefined;
 if (!m || typeof m !=="object") return null;
 if (!("baseline"in m) || !("optimized"in m)) return null;
 return m;
}

function scalarEntries(metrics: Record<string, unknown> | null | undefined): [string, number | string][] {
 if (!metrics) return [];
 if ("baseline"in metrics &&"optimized"in metrics) return [];
 return Object.entries(metrics).filter(
  // plan_hash is shown as the run's fingerprint in the header; a 64-char digest
  // makes a useless metric tile.
  ([k, v]) => k !=="plan_hash"&& (typeof v ==="number"|| typeof v ==="string")
 ) as [string, number | string][];
}

function formatMetric(key: string, v: number | string): string {
 if (typeof v ==="string") return v;
 if (/pct|percent|rate|util/i.test(key)) return `${v.toFixed(1)}${v <= 1 ?"":"%"}`;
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
  if (err.status === 0) return"Can't reach the API. Is the backend running on :8000?";
  if (err.status === 403) return"Your role can't run this action.";
  if (err.status === 429) return"Rate limited — wait a moment and try again.";
  return typeof err.detail ==="string"? err.detail : `Request failed (HTTP ${err.status}).`;
 }
 return err instanceof Error ? err.message :"Unexpected error.";
}
