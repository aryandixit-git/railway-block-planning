import {
 AlertTriangle,
 BadgeCheck,
 Boxes,
 CalendarClock,
 FileSearch,
 Fingerprint,
 ListChecks,
 Link2,
 Lock,
 ShieldCheck,
 ShieldX,
 Stamp,
} from"lucide-react";
import { useMemo, useState } from"react";
import { MetricCard } from"@/components/MetricCard";
import { MfaDialog } from"@/components/MfaDialog";
import { OccupancyTimeline, TONE_SWATCH, type BarTone, type TimelineItem, type TimelineLane } from"@/components/OccupancyTimeline";
import { PageHeader } from"@/components/PageHeader";
import { StatusBadge } from"@/components/StatusBadge";
import { Button } from"@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from"@/components/ui/card";
import { EmptyState, ErrorState, SkeletonRows } from"@/components/ui/empty";
import { Field, Input, Textarea } from"@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from"@/components/ui/table";
import { useToast } from"@/components/ui/toast";
import * as api from"@/lib/api";
import { ApiError } from"@/lib/api";
import { useAuth } from"@/lib/auth";
import { useAsync } from"@/lib/hooks";
import { getAuditLog } from"@/lib/api";
import { SOURCE_TONE, planTasksFromMetrics } from"@/lib/plan";
import type { AuditEntry, Decision, OptimizationResult, PlanTask, SourceSystem } from"@/lib/types";
import { cn, fmtDateTime, fmtDuration, fmtTime, num, shortHash, titleCase } from"@/lib/utils";

export function ApprovalView() {
 const { user, hasRole } = useAuth();
 const { toast } = useToast();
 const canApprove = hasRole("approver");

 const [runIdInput, setRunIdInput] = useState("");
 const [run, setRun] = useState<OptimizationResult | null>(null);
 const [loading, setLoading] = useState(false);
 const [loadError, setLoadError] = useState<string | null>(null);

 const [mode, setMode] = useState<null |"modify"|"reject">(null);
 const [note, setNote] = useState("");
 const [mfaOpen, setMfaOpen] = useState(false);
 const [mfaError, setMfaError] = useState<string | null>(null);
 const [busy, setBusy] = useState(false);
 // Bumped after a decision lands so the audit panel re-fetches: the decision has
 // just appended an entry, and a log that omits the action you performed a second
 // ago undercuts the whole point of showing it here.
 const [auditNonce, setAuditNonce] = useState(0);

 // What identifies the plan is its content, not the run that produced it.
 // metrics.plan_hash covers exactly the work/track/minute/bundle assignments, so
 // two runs of the same inputs share it; output_hash covers the whole solve return
 // (per-run timings included) and therefore moves every run. output_hash is still
 // the right optimistic-locking token to send with the decision — it just makes a
 // poor thing to label "fingerprint" on screen.
 const planHash = useMemo(() => {
  const v = (run?.metrics as Record<string, unknown> | null | undefined)?.plan_hash;
  return typeof v ==="string"? v : null;
 }, [run]);

 async function loadRun() {
  const id = Number(runIdInput);
  if (!id) return;
  setLoading(true);
  setLoadError(null);
  setRun(null);
  setMode(null);
  setNote("");
  try {
   setRun(await api.getOptimization(id));
  } catch (err) {
   setLoadError(
    err instanceof ApiError && err.status === 404
     ? `No optimization run #${id}.`
     : err instanceof Error
      ? err.message
      :"Failed to load run."
   );
  } finally {
   setLoading(false);
  }
 }

 async function submitDecision(decision: Decision, extra: { note?: string; mfa_code?: string }) {
  if (!run) return;
  setBusy(true);
  setMfaError(null);
  try {
   await api.approve(run.run_id, {
    decision,
    note: extra.note || null,
    mfa_code: extra.mfa_code || null,
    expected_output_hash: run.output_hash || null,
   });
   toast({
    title: `Plan ${pastTense(decision)}`,
    description: `Run #${run.run_id} · signed & recorded to the audit log.`,
    tone: decision ==="reject"?"warning":"success",
   });
   setMfaOpen(false);
   setMode(null);
   setNote("");
   setAuditNonce((n) => n + 1);
   // Refresh the run so its status reflects the decision.
   try {
    setRun(await api.getOptimization(run.run_id));
   } catch {
    /* non-fatal */
   }
  } catch (err) {
   handleDecisionError(err);
  } finally {
   setBusy(false);
  }
 }

 function handleDecisionError(err: unknown) {
  if (err instanceof ApiError) {
   if (err.status === 409) {
    toast({
     title:"Plan changed",
     description:"The plan's hash changed since you loaded it. Reload and review again before approving.",
     tone:"error",
    });
    loadRun();
    return;
   }
   const detail = typeof err.detail ==="string"? err.detail :"";
   // A rejected step-up code is neither a session nor a role failure — the backend
   // answers 403 with an MFA-code-specific detail. Match it before the role check.
   if (mfaOpen && /MFA code/i.test(detail)) {
    setMfaError("That code was rejected. Try the current code from your authenticator.");
    return;
   }
   if (err.status === 403 && !mfaOpen) {
    toast({ title:"Not permitted", description:"Approvals require the approver role.", tone:"error"});
    return;
   }
   const message = detail || `Request failed (HTTP ${err.status}).`;
   if (mfaOpen) setMfaError(message);
   else toast({ title:"Decision failed", description: message, tone:"error"});
   return;
  }
  const msg = err instanceof Error ? err.message :"Unexpected error.";
  if (mfaOpen) setMfaError(msg);
  else toast({ title:"Decision failed", description: msg, tone:"error"});
 }

 function onApproveClick() {
  // Approvals are MFA-gated on the backend; collect the code first.
  setMfaError(null);
  setMfaOpen(true);
 }

 return (
  <>
   <PageHeader
    eyebrow="Governance"
    title="Approvals & Audit"
    description="Load a run to see the plan it produced, then record a signed decision. Approvals are MFA-gated and bound to that run's integrity hash, so a plan that changed since you loaded it can't be approved. Every action is appended to a tamper-evident audit log."
   />

   {!canApprove ? (
    <div className="mb-5 flex items-start gap-2 rounded-xl border border-signal-amber/30 bg-warning-impact/10 px-4 py-2.5 text-sm text-[#7A5200]">
     <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-warning-impact"/>
     <span>
      You're signed in as <strong>{titleCase(user?.role ??"")}</strong>. You can review plans
      and verify the audit log, but recording a decision requires the <strong>approver</strong> role.
     </span>
    </div>
   ) : null}

   <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
    <div className="space-y-6">
     <Card>
      <CardHeader>
       <CardTitle>Review a plan</CardTitle>
      </CardHeader>
      <CardContent>
       <div className="flex items-end gap-3">
        <Field label="Optimization run ID"className="flex-1">
         <Input
          value={runIdInput}
          onChange={(e) => setRunIdInput(e.target.value.replace(/\D/g,""))}
          inputMode="numeric"
          placeholder="e.g. 2041"
          onKeyDown={(e) => e.key ==="Enter"&& loadRun()}
         />
        </Field>
        <Button onClick={loadRun} disabled={loading || !runIdInput}>
         <FileSearch className="h-4 w-4"/> Load
        </Button>
       </div>

       {loadError ? <p className="mt-3 text-sm text-safety-critical">{loadError}</p> : null}

       {run ? (
        <div className="mt-4 space-y-4">
         <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-outline-variant bg-surface px-4 py-3">
          <div>
           <p className="eyebrow">Run</p>
           <p className="tabular font-medium text-on-surface">#{run.run_id}</p>
          </div>
          <div>
           <p className="eyebrow">Status</p>
           <StatusBadge status={run.status} />
          </div>
          <div>
           <p className="eyebrow">Horizon</p>
           <p className="text-sm text-on-surface">{titleCase(run.horizon_type ??"—")}</p>
          </div>
          <div className="min-w-0 flex-1">
           <p className="eyebrow flex items-center gap-1">
            <Fingerprint className="h-3 w-3"/> Plan fingerprint
           </p>
           <p
            className="tabular truncate text-sm text-on-surface"
            title={planHash ?? undefined}
           >
            {planHash ??"— (run predates plan fingerprinting)"}
           </p>
           <p className="tabular mt-0.5 truncate text-[11px] text-on-surface-variant"title={run.output_hash ?? undefined}>
            run integrity {shortHash(run.output_hash)}
           </p>
          </div>
         </div>

         {canApprove ? (
          mode ? (
           <div className="rounded-xl border border-outline-variant p-4">
            <Field label={mode ==="modify"?"Modification request":"Reason for rejection"}>
             <Textarea
              autoFocus
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={
               mode ==="modify"
                ?"Describe the change the planner should make…"
                :"Explain why this plan is rejected…"
              }
             />
            </Field>
            <div className="mt-3 flex justify-end gap-2">
             <Button variant="ghost"onClick={() => setMode(null)} disabled={busy}>
              Cancel
             </Button>
             <Button
              variant={mode ==="reject"?"danger":"primary"}
              onClick={() => submitDecision(mode, { note })}
              disabled={busy || !note.trim()}
             >
              {busy ?"Recording…": mode ==="modify"?"Send back for changes":"Reject plan"}
             </Button>
            </div>
           </div>
          ) : (
           <div className="flex flex-wrap gap-2">
            <Button onClick={onApproveClick} disabled={busy}>
             <Stamp className="h-4 w-4"/> Approve…
            </Button>
            <Button variant="outline"onClick={() => setMode("modify")} disabled={busy}>
             Request modification
            </Button>
            <Button variant="outline"onClick={() => setMode("reject")} disabled={busy}>
             Reject
            </Button>
           </div>
          )
         ) : null}
        </div>
       ) : loading ? (
        <div className="mt-3">
         <SkeletonRows rows={2} cols={3} />
        </div>
       ) : null}
      </CardContent>
     </Card>
    </div>

    <AuditPanel refreshKey={auditNonce} />
   </div>

   {/* The plan the approver is being asked to sign. No extra fetch: getOptimization
       already returned metrics.schedule, and the review card above was simply
       discarding it. Full width rather than inside the left column — a 7-day Gantt
       at 1.4fr is unreadable. */}
   {run && !/fail|error/i.test(run.status) ? <PlanReview run={run} /> : null}

   <MfaDialog
    open={mfaOpen}
    onOpenChange={(v) => {
     setMfaOpen(v);
     if (!v) setMfaError(null);
    }}
    onConfirm={(code) => submitDecision("approve", { mfa_code: code })}
    busy={busy}
    error={mfaError}
   />
  </>
 );
}

function AuditPanel({ refreshKey }: { refreshKey: number }) {
 const { toast } = useToast();
 const log = useAsync<AuditEntry[]>(() => getAuditLog(), [refreshKey]);
 const [verifying, setVerifying] = useState(false);
 const [intact, setIntact] = useState<boolean | null>(null);

 async function verify() {
  setVerifying(true);
  try {
   const res = await api.verifyAudit();
   setIntact(res.intact);
   // Re-read the log too — "Verify" is the user's way of asking whether what
   // they're looking at is still the truth, so it should also be current.
   log.reload();
   toast({
    title: res.intact ?"Audit log verified":"Audit log broken",
    description: res.intact
     ?"The hash chain is intact — no tampering detected."
     :"The hash chain failed verification.",
    tone: res.intact ?"success":"error",
   });
  } catch (err) {
   toast({
    title:"Couldn't verify",
    description:
     err instanceof ApiError && err.status === 403
      ?"Verification requires the auditor or approver role."
      : err instanceof Error
       ? err.message
       :"Verification failed.",
    tone:"error",
   });
  } finally {
   setVerifying(false);
  }
 }

 return (
  <Card>
   <CardHeader>
    <div>
     <CardTitle>Audit log</CardTitle>
     <p className="mt-0.5 text-sm text-on-surface-variant">SHA-256 hash-chained · tamper-evident</p>
    </div>
    <Button variant="outline"size="sm"onClick={verify} disabled={verifying}>
     <BadgeCheck className="h-4 w-4"/> {verifying ?"Verifying…":"Verify"}
    </Button>
   </CardHeader>
   <CardContent className="space-y-4">
    {intact != null ? (
     <div
      className={
      "flex items-center gap-2 rounded-xl border px-3 py-2 text-sm"+
       (intact
        ?"border-signal-green/30 bg-success-optimized/10 text-success-optimized"
        :"border-signal-red/30 bg-safety-critical/10 text-safety-critical")
      }
     >
      {intact ? <ShieldCheck className="h-4 w-4"/> : <ShieldX className="h-4 w-4"/>}
      {intact ?"Chain intact — verified against GET /audit/verify.":"Chain verification failed."}
     </div>
    ) : null}

    {log.loading ? (
     <SkeletonRows rows={5} cols={2} />
    ) : log.error ? (
     <ErrorState error={log.error} onRetry={log.reload} />
    ) : (log.data?.length ?? 0) === 0 ? (
     <EmptyState title="No audit entries"icon={Link2} />
    ) : (
     <div className="max-h-[420px] overflow-y-auto">
      <Table>
       <THead>
        <TR>
         <TH>Action</TH>
         <TH>Actor</TH>
         <TH>Hash</TH>
        </TR>
       </THead>
       <TBody>
        {log.data!.map((e) => (
         <TR key={e.id}>
          <TD>
           <p className="font-medium text-on-surface">{titleCase(e.action)}</p>
           <p className="text-xs text-on-surface-variant">
            {e.entity} · {fmtDateTime(e.timestamp)}
           </p>
          </TD>
          <TD className="text-sm">{e.actor_id}</TD>
          <TD>
           <span
            className="tabular text-xs text-on-primary-container"
            title={`entry ${e.entry_hash}\nprev ${e.prev_hash ??"∅ (genesis)"}`}
           >
            {shortHash(e.entry_hash)}
           </span>
          </TD>
         </TR>
        ))}
       </TBody>
      </Table>
     </div>
    )}
   </CardContent>
  </Card>
 );
}

function pastTense(d: Decision): string {
 return d ==="approve"?"approved": d ==="reject"?"rejected":"sent back for modification";
}

/**
 * The plan itself — what the approver is actually being asked to sign. Every value
 * here comes from the run already in state: GET /optimization/{run_id} returns the
 * solver's own metrics.schedule, and the review card above was discarding it, so
 * approving meant signing a hash rather than a plan.
 */
function PlanReview({ run }: { run: OptimizationResult }) {
 const metrics = (run.metrics ?? null) as Record<string, unknown> | null;
 const tasks = useMemo(() => planTasksFromMetrics(metrics), [metrics]);
 // One lane per track would hide concurrency: bundled possessions overlap on the
 // same track, and the timeline centres every bar in its lane, so the shorter of
 // two overlapping windows vanishes under the longer one. Run 13 does exactly that
 // — tasks 368/438 share a start, 28/308 share a start — and an invisible
 // possession on the approval screen is a possession approved unseen. So pack
 // overlapping windows into sub-lanes rather than reusing buildPlanBoard, whose
 // one-lane-per-track board is fine for a read-only summary but not for signing.
 const board = useMemo(() => {
  if (tasks.length === 0) return null;
  const byTrack = new Map<number, PlanTask[]>();
  for (const t of tasks) byTrack.set(t.track_id, [...(byTrack.get(t.track_id) ?? []), t]);
  const lanes: TimelineLane[] = [];
  const items: TimelineItem[] = [];
  for (const trackId of [...byTrack.keys()].sort((a, b) => a - b)) {
   const rows = [...byTrack.get(trackId)!].sort((a, b) => a.start_min - b.start_min);
   const laneEnds: number[] = [];
   for (const t of rows) {
    let slot = laneEnds.findIndex((end) => end <= t.start_min);
    if (slot === -1) {
     laneEnds.push(t.end_min);
     slot = laneEnds.length - 1;
     lanes.push({
      id: `${trackId}#${slot}`,
      label: `Track ${trackId}`,
      sublabel: slot === 0 ? undefined :"concurrent",
     });
    } else {
     laneEnds[slot] = t.end_min;
    }
    items.push({
     laneId: `${trackId}#${slot}`,
     startMin: t.start_min,
     endMin: t.end_min,
     label: t.emergency ?"Emergency": `#${t.task_id}`,
     tone: t.emergency ?"amber": t.source_system ? SOURCE_TONE[t.source_system] :"rail",
     forced: t.forced,
     bundleId: t.bundle_id,
     detail: [t.asset_type && titleCase(t.asset_type), ...flagText(t)].filter(Boolean).join(" · ") || undefined,
    });
   }
  }
  const horizonMin = Math.ceil(Math.max(60, ...tasks.map((t) => t.end_min)) / 1440) * 1440;
  return { lanes, items, horizonMin };
 }, [tasks]);
 // planTasksFromMetrics keeps only what a board needs. A reviewer also wants the
 // wall-clock window, whether the window sits inside the traffic peak, and which
 // block the possession was granted on, so read those off the raw rows.
 const rawById = useMemo(() => {
  const rows = (metrics as { schedule?: unknown } | null)?.schedule;
  const byId = new Map<number, Record<string, unknown>>();
  if (Array.isArray(rows)) {
   for (const r of rows) {
    if (!r || typeof r !=="object") continue;
    const row = r as Record<string, unknown>;
    if (typeof row.task_id ==="number") byId.set(row.task_id, row);
   }
  }
  return byId;
 }, [metrics]);

 const ordered = useMemo(
  () => [...tasks].sort((a, b) => a.start_min - b.start_min || a.track_id - b.track_id),
  [tasks]
 );

 const mnum = (k: string): number | null => (typeof metrics?.[k] ==="number"? (metrics[k] as number) : null);
 const mlist = (k: string): number[] => {
  const v = metrics?.[k];
  return Array.isArray(v) ? v.filter((x): x is number => typeof x ==="number") : [];
 };

 const possessionMin = tasks.reduce((sum, t) => sum + (t.end_min - t.start_min), 0);
 const capacityMin = mnum("possession_capacity_min");
 const lockMin = mnum("lock_min");
 const lockUntil = typeof metrics?.lock_until_iso ==="string"? metrics.lock_until_iso : null;
 const excluded: { label: string; ids: number[]; why: string }[] = [
  { label:"Not scheduled", ids: mlist("unscheduled_task_ids"), why:"in horizon, but the solver found no window for them"},
  { label:"Unplaceable", ids: mlist("unplaceable_task_ids"), why:"no track and window in scope could host the work at all"},
  { label:"Locked out", ids: mlist("locked_out_task_ids"), why:"would have had to start inside the frozen near term"},
 ].filter((g) => g.ids.length > 0);
 return (
  <Card className="mt-6">
   <CardHeader>
    <div>
     <CardTitle>Plan under review</CardTitle>
     <p className="mt-0.5 text-sm text-on-surface-variant">
      Every possession this run scheduled, exactly as the solver returned it — review
      this before recording a decision.
     </p>
    </div>
    <StatusBadge status={run.status} />
   </CardHeader>
   <CardContent className="space-y-5">
    {metrics?.reproducible === false ? (
     <div className="flex items-start gap-2 rounded-xl border border-signal-amber/30 bg-warning-impact/10 px-4 py-2.5 text-sm text-[#7A5200]">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning-impact"/>
      <span>
       This solve stopped on its wall-clock limit, so re-running the same inputs can
       return a different plan of comparable quality. The plan below is valid — it is
       just not the only answer the solver would give.
      </span>
     </div>
    ) : null}

    {metrics?.safety_all_scheduled === false ? (
     <div className="flex items-start gap-2 rounded-xl border border-signal-red/30 bg-safety-critical/10 px-4 py-2.5 text-sm text-safety-critical">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0"/>
      <span>
       Not every safety-critical task is in this plan. Check the exclusions below
       before approving.
      </span>
     </div>
    ) : null}
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
     <MetricCard
      label="Work scheduled"
      value={`${num(mnum("tasks_scheduled"))} / ${num(mnum("tasks_total"))}`}
      icon={ListChecks}
      hint={
       mnum("tasks_out_of_horizon")
        ? `${num(mnum("tasks_out_of_horizon"))} more tasks lie outside this horizon`
        : undefined
      }
     />
     <MetricCard
      label="Possession time"
      value={fmtDuration(possessionMin)}
      icon={CalendarClock}
      hint={
       capacityMin
        ? `${num((possessionMin / capacityMin) * 100, 1)}% of ${fmtDuration(capacityMin)} permitted`
        : undefined
      }
     />
     <MetricCard
      label="Bundled windows"
      value={`${num(mnum("bundles_used"))} / ${num(mnum("bundles_detected"))}`}
      icon={Boxes}
      hint="co-scheduled possessions, of those the bundler found"
     />
     <MetricCard
      label="Frozen near term"
      value={fmtDuration(lockMin)}
      icon={Lock}
      hint={lockUntil ? `no new work before ${fmtDateTime(lockUntil)}` : undefined}
     />
    </div>
    {!board ? (
     <EmptyState
      title="This run recorded no plan"
      description="The solver returned no scheduled possessions for this horizon, so there is nothing here to approve."
      icon={ListChecks}
     />
    ) : (
     <>
      <div>
       <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="eyebrow">Possession board</p>
        <div className="flex flex-wrap items-center gap-3 text-xs text-on-surface-variant">
         {(Object.keys(SOURCE_TONE) as SourceSystem[]).map((s) => (
          <LegendChip key={s} tone={SOURCE_TONE[s]} label={s} />
         ))}
         <LegendChip tone="amber"label="Emergency"/>
         <span className="inline-flex items-center gap-1.5">
          <Lock className="h-3 w-3"/> locked in place
         </span>
        </div>
       </div>
       <OccupancyTimeline
        lanes={board.lanes}
        items={board.items}
        horizonMin={board.horizonMin}
        lockMin={lockMin ?? undefined}
       />
      </div>
      <div>
       <p className="eyebrow mb-2">Scheduled possessions</p>
       <div className="max-h-[420px] overflow-y-auto">
        <Table>
         <THead>
          <TR>
           <TH>Task</TH>
           <TH>Asset</TH>
           <TH>Track</TH>
           <TH>Window</TH>
           <TH>Duration</TH>
           <TH>Flags</TH>
          </TR>
         </THead>
         <TBody>
          {ordered.map((t) => {
           const raw = rawById.get(t.task_id);
           const startIso = typeof raw?.start_iso ==="string"? raw.start_iso : null;
           const endIso = typeof raw?.end_iso ==="string"? raw.end_iso : null;
           const flags = flagText(t, raw);
           return (
            <TR key={`${t.task_id}-${t.start_min}`}>
             <TD className="tabular font-medium text-on-surface">#{t.task_id}</TD>
             <TD className="text-sm">
              {t.asset_type ? titleCase(t.asset_type) :"—"}
              {t.source_system ? (
               <span className="text-on-surface-variant"> · {t.source_system}</span>
              ) : null}
             </TD>
             <TD className="tabular text-sm">{t.track_id}</TD>
             <TD className="text-sm whitespace-nowrap">
              {startIso ? fmtDateTime(startIso) : `+${fmtDuration(t.start_min)}`}
              <span className="text-on-surface-variant">
               {" → "}
               {endIso ? fmtTime(endIso) : `+${fmtDuration(t.end_min)}`}
              </span>
             </TD>
             <TD className="tabular text-sm">{fmtDuration(t.end_min - t.start_min)}</TD>
             <TD>
              {flags.length === 0 ? (
               <span className="text-sm text-on-surface-variant">—</span>
              ) : (
               <div className="flex flex-wrap gap-1">
                {flags.map((f) => (
                 <span
                  key={f}
                  className="rounded-md border border-outline-variant px-1.5 py-0.5 text-[11px] text-on-surface-variant"
                 >
                  {f}
                 </span>
                ))}
               </div>
              )}
             </TD>
            </TR>
           );
          })}
         </TBody>
        </Table>
       </div>
      </div>
     </>
    )}
    {excluded.length > 0 ? (
     <div className="rounded-xl border border-outline-variant bg-surface px-4 py-3">
      <p className="eyebrow mb-1.5">Left out of this plan</p>
      <div className="space-y-1.5">
       {excluded.map((g) => (
        <p key={g.label} className="text-sm text-on-surface">
         <span className="font-medium">{g.label}</span>{" "}
         <span className="text-on-surface-variant">({g.why})</span>:{" "}
         <span className="tabular">{g.ids.map((id) => `#${id}`).join(", ")}</span>
        </p>
       ))}
      </div>
     </div>
    ) : null}
   </CardContent>
  </Card>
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

/**
 * Why a possession sits where it does, as short badges. `raw` is the solver's own
 * schedule row: in_peak and block_id survive only there, since PlanTask drops them.
 */
function flagText(t: PlanTask, raw?: Record<string, unknown>): string[] {
 const flags: string[] = [];
 if (t.forced) flags.push("locked");
 if (t.emergency) flags.push("emergency");
 if (t.in_bundle) flags.push(t.bundle_id != null ? `bundle ${t.bundle_id}` :"bundled");
 if (raw?.in_peak === true) flags.push("in peak");
 if (typeof raw?.block_id ==="number") flags.push(`block ${raw.block_id}`);
 return flags;
}
