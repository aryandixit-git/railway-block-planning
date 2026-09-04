import { AlertTriangle, ArrowDownRight, ArrowUpRight, GitBranch, Play, Timer, Zap } from"lucide-react";
import { type ReactNode, useMemo, useState } from"react";
import { MetricCard } from"@/components/MetricCard";
import { OccupancyTimeline, TONE_SWATCH, type BarTone } from"@/components/OccupancyTimeline";
import { PageHeader } from"@/components/PageHeader";
import { RoleNotice } from"@/components/RoleNotice";
import { Button } from"@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from"@/components/ui/card";
import { Field, Input } from"@/components/ui/input";
import { Select } from"@/components/ui/select";
import { Spinner } from"@/components/ui/spinner";
import { useToast } from"@/components/ui/toast";
import * as api from"@/lib/api";
import { ApiError } from"@/lib/api";
import { useAuth } from"@/lib/auth";
import { useAsync } from"@/lib/hooks";
import { buildPlanBoard, planTasksFromMetrics } from"@/lib/plan";
import type { OptimizationResult, PlanTask } from"@/lib/types";
import { cn, fmtDuration } from"@/lib/utils";

/*
 What-if / Emergency re-optimization (Master Plan §6, Analysis Day-4 scenario).

 Two-step demo: (1) establish a baseline block plan, then (2) inject an
 unplanned emergency possession on a section and re-optimize *warm-started* from
 that baseline. The solver repairs the plan around the forced emergency in
 seconds (repair_hint), and we show the speed proof + exactly what moved. Both
 runs use the same POST /optimization/run endpoint the Optimization page uses;
 the only additions are the optional `event` + `warm_start_from_run_id` fields.
*/
export function WhatIf() {
 const { toast } = useToast();
 const { hasRole } = useAuth();
 const sections = useAsync(() => api.getSections(), []);
 // Both runs on this page hit POST /optimization/run, which is
 // require_role(planner, controller) — an approver reviews plans, not builds them.
 const canRun = hasRole("planner","controller");

 // Shared run scope for both the baseline and the re-optimization.
 const [horizon, setHorizon] = useState<"weekly"|"monthly">("weekly");
 const [sectionId, setSectionId] = useState("");
 // Frozen near term. Both runs on this page must use the SAME value or the
 // comparison is between two different problems, not two answers to one — so it
 // lives here, beside horizon and scope, rather than being hardcoded per call.
 const [lockHours, setLockHours] = useState("48");
 const lockFirstHours = Math.max(0, Number(lockHours) || 0);

 const [baseBusy, setBaseBusy] = useState(false);
 const [baseStatus, setBaseStatus] = useState("");
 const [baseRun, setBaseRun] = useState<OptimizationResult | null>(null);

 // Emergency event form.
 const [evSectionId, setEvSectionId] = useState("");
 const [evAsset, setEvAsset] = useState("Emergency possession");
 const [evDuration, setEvDuration] = useState("120");
 const [evCrew, setEvCrew] = useState("4");
 const [evNote, setEvNote] = useState("");

 const [reBusy, setReBusy] = useState(false);
 const [reStatus, setReStatus] = useState("");
 const [reRun, setReRun] = useState<OptimizationResult | null>(null);

 const sectionOptions = [
  { value:"", label:"All sections"},
  ...(sections.data ?? []).map((s) => ({ value: String(s.section_id), label: s.name })),
 ];
 const evSectionOptions = (sections.data ?? []).map((s) => ({
  value: String(s.section_id),
  label: s.name,
 }));

 async function runBase() {
  setBaseBusy(true);
  setBaseStatus("queued");
  setBaseRun(null);
  setReRun(null);
  try {
   const accepted = await api.startOptimization({
    horizon_type: horizon,
    section_ids: sectionId ? [Number(sectionId)] : null,
    lock_first_hours: lockFirstHours,
   });
   const result = await api.pollRun(api.getOptimization, accepted.run_id, {
    onTick: (r) => setBaseStatus(r.status),
   });
   setBaseRun(result);
   if (/fail|error/i.test(result.status)) {
    toast({ title:"Baseline failed", description: `Run ${result.run_id} ended as ${result.status}.`, tone:"error"});
   } else {
    // Default the emergency to the scoped section (if any) so the demo is one click away.
    if (sectionId) setEvSectionId(sectionId);
    toast({ title:"Baseline ready", description: `Run #${result.run_id} is the plan to disturb.`, tone:"success"});
   }
  } catch (err) {
   toast({ title:"Couldn't run baseline", description: errMsg(err), tone:"error"});
  } finally {
   setBaseBusy(false);
  }
 }

 async function runReopt() {
  if (!baseRun || !evSectionId) return;
  setReBusy(true);
  setReStatus("queued");
  setReRun(null);
  try {
   const accepted = await api.startOptimization({
    horizon_type: horizon,
    section_ids: sectionId ? [Number(sectionId)] : null,
    lock_first_hours: lockFirstHours,
    warm_start_from_run_id: baseRun.run_id,
    event: {
     section_id: Number(evSectionId),
     asset_type: evAsset.trim() ||"Emergency possession",
     estimated_duration: Number(evDuration) || 120,
     crew: Number(evCrew) || 0,
     note: evNote.trim() || undefined,
    },
   });
   const result = await api.pollRun(api.getOptimization, accepted.run_id, {
    onTick: (r) => setReStatus(r.status),
   });
   setReRun(result);
   if (/fail|error/i.test(result.status)) {
    toast({ title:"Re-optimization failed", description: `Run ${result.run_id} ended as ${result.status}.`, tone:"error"});
   } else {
    toast({ title:"Plan repaired", description: `Run #${result.run_id} re-planned around the emergency.`, tone:"success"});
   }
  } catch (err) {
   toast({ title:"Couldn't re-optimize", description: errMsg(err), tone:"error"});
  } finally {
   setReBusy(false);
  }
 }

 const baseTasks = useMemo(() => planTasksFromMetrics(baseRun?.metrics), [baseRun]);
 const reTasks = useMemo(() => planTasksFromMetrics(reRun?.metrics), [reRun]);
 const board = useMemo(() => buildPlanBoard(reTasks), [reTasks]);
 const delta = useMemo(() => computeDelta(baseTasks, reTasks), [baseTasks, reTasks]);

 const reOk = reRun != null && !/fail|error/i.test(reRun.status);
 const warmStarted = metricBool(reRun?.metrics,"warm_started");
 const evEcho = (reRun?.metrics as { event?: EventEcho } | null | undefined)?.event ?? null;

 const baseBranches = metricNum(baseRun?.metrics,"num_branches");
 const reBranches = metricNum(reRun?.metrics,"num_branches");
 const baseSolve = metricNum(baseRun?.metrics,"solve_time_sec");
 const reSolve = metricNum(reRun?.metrics,"solve_time_sec");

 return (
  <>
   <PageHeader
    eyebrow="Event-triggered re-optimization"
    title="What-if / Re-optimize"
    description="Establish a block plan, then inject an unplanned emergency possession and re-optimize warm-started from that plan. The CP-SAT solver repairs the schedule around the forced emergency in seconds — this shows the speed and exactly which tasks moved."
   />

   <RoleNotice allowed={["planner","controller"]} action="running or re-optimizing a plan"/>

   {/* Step 1 — baseline */}
   <Card className="mb-6">
    <CardHeader>
     <div>
      <CardTitle>
       <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-primary text-[11px] font-semibold text-white">1</span>
       Establish baseline plan
      </CardTitle>
      <p className="mt-0.5 text-sm text-steel">The plan the emergency will disturb.</p>
     </div>
    </CardHeader>
    <CardContent>
     <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Field label="Horizon">
       <Select
        options={[
         { value:"weekly", label:"Weekly"},
         { value:"monthly", label:"Monthly"},
        ]}
        value={horizon}
        onChange={(e) => setHorizon(e.target.value as"weekly"|"monthly")}
       />
      </Field>
      <Field label="Section scope"hint="Narrow to one section for a sharper demo">
       <Select options={sectionOptions} value={sectionId} onChange={(e) => setSectionId(e.target.value)} />
      </Field>
      <Field label="Lock first (hours)"hint="Applies to both runs below">
       <Input
        value={lockHours}
        onChange={(e) => setLockHours(e.target.value.replace(/\D/g,""))}
        inputMode="numeric"
       />
      </Field>
      <Field label="&nbsp;" hint="&nbsp;">
       <Button className="w-full" onClick={runBase} disabled={baseBusy || !canRun} title={canRun ? undefined :"Planner or controller role required"}>
        {baseBusy ? <Spinner className="h-4 w-4"/> : <Play className="h-4 w-4"/>}
        {baseBusy ?"Running…":"Run base plan"}
       </Button>
      </Field>
     </div>
     {baseBusy ? <StatusLine label="Baseline"status={baseStatus} /> : null}
     {baseRun && !/fail|error/i.test(baseRun.status) ? (
      <p className="mt-3 text-sm text-steel">
       Baseline is run <span className="tabular font-medium text-ink">#{baseRun.run_id}</span> ·{""}
       {baseTasks.length} scheduled task{baseTasks.length === 1 ?"":"s"}
       {baseBranches != null ? (
        <> · <span className="tabular">{baseBranches.toLocaleString()}</span> search branches</>
       ) : null}
       . Now inject an emergency below.
      </p>
     ) : null}
    </CardContent>
   </Card>

   {/* Step 2 — emergency event */}
   <Card className={cn("mb-6", !baseRun &&"opacity-60")}>
    <CardHeader>
     <div>
      <CardTitle>
       <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-primary text-[11px] font-semibold text-white">2</span>
       Inject emergency &amp; re-optimize
      </CardTitle>
      <p className="mt-0.5 text-sm text-steel">
       A forced possession seizing the section&apos;s crew for its duration — the solver must fit it in and reshuffle around it.
      </p>
     </div>
    </CardHeader>
    <CardContent>
     <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <Field label="Affected section">
       <Select
        options={[{ value:"", label:"Select a section…"}, ...evSectionOptions]}
        value={evSectionId}
        onChange={(e) => setEvSectionId(e.target.value)}
       />
      </Field>
      <Field label="Nature">
       <Input value={evAsset} onChange={(e) => setEvAsset(e.target.value)} placeholder="Emergency possession"/>
      </Field>
      <Field label="Duration (min)"hint="1–1440">
       <Input
        value={evDuration}
        onChange={(e) => setEvDuration(e.target.value.replace(/\D/g,""))}
        inputMode="numeric"
       />
      </Field>
      <Field label="Crew demanded"hint="0–50; higher = more contention">
       <Input
        value={evCrew}
        onChange={(e) => setEvCrew(e.target.value.replace(/\D/g,""))}
        inputMode="numeric"
       />
      </Field>
      <Field label="Note (optional)">
       <Input value={evNote} onChange={(e) => setEvNote(e.target.value)} placeholder="e.g. washout at km 42"/>
      </Field>
      <Field label="&nbsp;" hint="&nbsp;">
       <Button
        className="w-full"
        variant="danger"
        onClick={runReopt}
        disabled={reBusy || !baseRun || !evSectionId || !canRun}
        title={canRun ? undefined :"Planner or controller role required"}
       >
        {reBusy ? <Spinner className="h-4 w-4"/> : <Zap className="h-4 w-4"/>}
        {reBusy ?"Re-optimizing…":"Re-optimize (warm start)"}
       </Button>
      </Field>
     </div>
     {!baseRun ? (
      <p className="mt-3 text-sm text-steel">Run the base plan first — the re-optimization warm-starts from it.</p>
     ) : null}
     {reBusy ? <StatusLine label="Re-optimization"status={reStatus} /> : null}
    </CardContent>
   </Card>

   {reRun && /fail|error/i.test(reRun.status) ? (
    <Card className="mb-6">
     <CardContent>
      <p className="text-sm text-signal-red">
       Re-optimization run #{reRun.run_id} ended as <strong>{reRun.status}</strong>. Check the backend worker logs (RQ).
      </p>
     </CardContent>
    </Card>
   ) : null}

   {/* Results */}
   {reOk ? (
    <>
     <Card className="mb-6">
      <CardHeader>
       <div>
        <CardTitle className="flex items-center gap-2">
         Repaired plan · run <span className="tabular">#{reRun!.run_id}</span>
         {warmStarted ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-rail-light px-2 py-0.5 text-[11px] font-semibold text-rail-dark">
           <GitBranch className="h-3 w-3"/> warm-started
          </span>
         ) : null}
        </CardTitle>
        {evEcho ? (
         <p className="mt-0.5 flex items-center gap-1.5 text-sm text-steel">
          <AlertTriangle className="h-3.5 w-3.5 text-signal-amber"/>
          {evEcho.asset_type ??"Emergency possession"} on section{""}
          <span className="tabular">{evEcho.section_id}</span> · {fmtDuration(evEcho.estimated_duration ?? 0)} · crew{""}
          <span className="tabular">{evEcho.crew ?? 0}</span>
          {evEcho.note ? <> · {evEcho.note}</> : null}
         </p>
        ) : null}
       </div>
      </CardHeader>
      <CardContent className="space-y-5">
       <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MetricCard
         label="Solve time"
         value={reSolve != null ? reSolve.toFixed(2) :"—"}
         unit="s"
         icon={Timer}
         delta={
          reSolve != null && baseSolve != null
           ? { value: Math.round((reSolve - baseSolve) * 100) / 100, suffix:"s", goodWhenNegative: true }
           : null
         }
         hint={baseSolve != null ? `baseline ${baseSolve.toFixed(2)}s` : undefined}
        />
        <MetricCard
         label="Search branches"
         value={reBranches != null ? reBranches.toLocaleString() :"—"}
         icon={GitBranch}
         delta={
          reBranches != null && baseBranches != null
           ? { value: reBranches - baseBranches, goodWhenNegative: true }
           : null
         }
         hint={baseBranches != null ? `baseline ${baseBranches.toLocaleString()}` : undefined}
        />
        <MetricCard label="Tasks moved"value={delta.moved.length} icon={ArrowUpRight} hint={`${delta.unchanged} unchanged`} />
        <MetricCard
         label="Added / dropped"
         value={`${delta.added.length} / ${delta.dropped.length}`}
         icon={ArrowDownRight}
         hint="incl. the emergency"
        />
       </div>

       {board ? (
        <div>
         <p className="eyebrow mb-2">Repaired schedule</p>
         <OccupancyTimeline
          lanes={board.lanes}
          items={board.items}
          horizonMin={board.horizonMin}
          lockMin={Number((reRun!.metrics as Record<string, unknown> | null)?.lock_min ?? 0) || 0}
         />
         <div className="mt-3 flex flex-wrap gap-3 text-xs text-steel">
          <LegendChip tone="amber"label="Emergency (forced)"/>
          <LegendChip tone="rail"label="Track (TMS)"/>
          <LegendChip tone="green"label="Signal (SMMS)"/>
          <LegendChip tone="secondary"label="Traction (TDMS)"/>
          <span className="inline-flex items-center gap-1">🔒 must schedule (safety / overdue)</span>
          <span className="inline-flex items-center gap-1.5">
           <span className="h-2.5 w-6 rounded-sm bg-outline-variant/25 ring-1 ring-inset ring-outline"/>
           frozen near term ({lockFirstHours}h lock)
          </span>
         </div>
        </div>
       ) : null}
      </CardContent>
     </Card>

     <Card>
      <CardHeader>
       <div>
        <CardTitle>What changed</CardTitle>
        <p className="mt-0.5 text-sm text-steel">
         Baseline run #{baseRun!.run_id} vs repaired run #{reRun!.run_id}, diffed by task.
        </p>
       </div>
      </CardHeader>
      <CardContent className="grid gap-5 lg:grid-cols-3">
       <DeltaColumn title="Added"tone="added"count={delta.added.length}>
        {delta.added.map((t) => (
         <DeltaRow
          key={t.task_id}
          label={t.emergency ?"Emergency possession": `Task #${t.task_id}`}
          detail={`track ${t.track_id} · starts ${fmtDuration(t.start_min)} in`}
          emphasis={t.emergency}
         />
        ))}
       </DeltaColumn>
       <DeltaColumn title="Moved"tone="moved"count={delta.moved.length}>
        {delta.moved.map((m) => (
         <DeltaRow
          key={m.task.task_id}
          label={`Task #${m.task.task_id}`}
          detail={`${m.deltaMin > 0 ?"delayed":"pulled earlier"} by ${fmtDuration(Math.abs(m.deltaMin))}`}
         />
        ))}
       </DeltaColumn>
       <DeltaColumn title="Dropped"tone="dropped"count={delta.dropped.length}>
        {delta.dropped.map((t) => (
         <DeltaRow key={t.task_id} label={`Task #${t.task_id}`} detail={`was on track ${t.track_id}`} />
        ))}
       </DeltaColumn>
      </CardContent>
     </Card>
    </>
   ) : null}
  </>
 );
}

// --- delta -----------------------------------------------------------------

interface EventEcho {
 section_id: number;
 asset_type?: string;
 estimated_duration?: number;
 crew?: number;
 note?: string;
}

interface MovedTask {
 task: PlanTask;
 deltaMin: number;
}

/**
 * Diff two plan-task lists by task_id: what the emergency forced into the plan
 * (added, incl. the sentinel emergency), what shifted (moved, with Δ start),
 * what fell out (dropped), and how many held (unchanged).
 */
function computeDelta(baseTasks: PlanTask[], reTasks: PlanTask[]) {
 const baseById = new Map(baseTasks.map((t) => [t.task_id, t]));
 const reById = new Map(reTasks.map((t) => [t.task_id, t]));
 const added: PlanTask[] = [];
 const moved: MovedTask[] = [];
 let unchanged = 0;
 for (const t of reTasks) {
  const prev = baseById.get(t.task_id);
  if (!prev) {
   added.push(t);
   continue;
  }
  const deltaMin = t.start_min - prev.start_min;
  if (deltaMin !== 0) moved.push({ task: t, deltaMin });
  else unchanged++;
 }
 const dropped = baseTasks.filter((t) => !reById.has(t.task_id));
 // Emergency first, then by task id, so the injected disturbance leads the list.
 added.sort((a, b) => Number(!!b.emergency) - Number(!!a.emergency) || a.task_id - b.task_id);
 moved.sort((a, b) => Math.abs(b.deltaMin) - Math.abs(a.deltaMin));
 return { added, moved, dropped, unchanged };
}

function metricNum(m: Record<string, unknown> | null | undefined, key: string): number | null {
 const v = (m ?? {})[key];
 return typeof v ==="number"? v : null;
}

function metricBool(m: Record<string, unknown> | null | undefined, key: string): boolean {
 return (m ?? {})[key] === true;
}

// --- presentational helpers ------------------------------------------------

function StatusLine({ label, status }: { label: string; status: string }) {
 return (
  <div className="mt-3 flex items-center gap-2 text-sm text-steel">
   <Spinner className="h-4 w-4 text-rail"/>
   <span>
    {label}: <span className="tabular text-ink">{status ||"starting"}</span>… polling for completion.
   </span>
  </div>
 );
}

function LegendChip({ tone, label }: { tone: BarTone; label: string }) {
 return (
  <span className="inline-flex items-center gap-1.5">
   <span className={cn("h-2.5 w-2.5 rounded-sm", TONE_SWATCH[tone])} />
   {label}
  </span>
 );
}

function DeltaColumn({
 title,
 tone,
 count,
 children,
}: {
 title: string;
 tone:"added"|"moved"|"dropped";
 count: number;
 children: ReactNode;
}) {
 const dot = tone ==="added"?"bg-signal-green": tone ==="moved"?"bg-signal-amber":"bg-signal-red";
 return (
  <div>
   <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-ink">
    <span className={cn("h-2 w-2 rounded-full", dot)} />
    {title}
    <span className="tabular text-steel">({count})</span>
   </p>
   {count === 0 ? (
    <p className="text-sm text-steel/70">None.</p>
   ) : (
    <ul className="space-y-1.5">{children}</ul>
   )}
  </div>
 );
}

function DeltaRow({ label, detail, emphasis }: { label: string; detail: string; emphasis?: boolean }) {
 return (
  <li
   className={cn(
   "rounded-lg border px-2.5 py-1.5 text-sm",
    emphasis ?"border-signal-amber/50 bg-signal-amber/10":"border-line"
   )}
  >
   <span className={cn("font-medium", emphasis ?"text-[#7A5200]":"text-ink")}>{label}</span>
   <span className="ml-1 text-steel">— {detail}</span>
  </li>
 );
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
