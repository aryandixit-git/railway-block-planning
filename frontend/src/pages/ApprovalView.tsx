import {
  BadgeCheck,
  FileSearch,
  Fingerprint,
  Link2,
  ShieldCheck,
  ShieldX,
  Stamp,
} from "lucide-react";
import { useState } from "react";
import { MfaDialog } from "@/components/MfaDialog";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/empty";
import { Field, Input, Textarea } from "@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAsync } from "@/lib/hooks";
import { getAuditLog, USING_MOCK } from "@/lib/mock";
import type { AuditEntry, Decision, OptimizationResult } from "@/lib/types";
import { fmtDateTime, shortHash, titleCase } from "@/lib/utils";

export function ApprovalView() {
  const { user, hasRole } = useAuth();
  const { toast } = useToast();
  const canApprove = hasRole("approver");

  const [runIdInput, setRunIdInput] = useState("");
  const [run, setRun] = useState<OptimizationResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [mode, setMode] = useState<null | "modify" | "reject">(null);
  const [note, setNote] = useState("");
  const [mfaOpen, setMfaOpen] = useState(false);
  const [mfaError, setMfaError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
            : "Failed to load run."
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
        tone: decision === "reject" ? "warning" : "success",
      });
      setMfaOpen(false);
      setMode(null);
      setNote("");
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
          title: "Plan changed",
          description: "The plan's hash changed since you loaded it. Reload and review again before approving.",
          tone: "error",
        });
        loadRun();
        return;
      }
      if (err.status === 401 && mfaOpen) {
        setMfaError("That code was rejected. Try the current code from your authenticator.");
        return;
      }
      if (err.status === 403) {
        toast({ title: "Not permitted", description: "Approvals require the approver role.", tone: "error" });
        return;
      }
      const detail = typeof err.detail === "string" ? err.detail : `Request failed (HTTP ${err.status}).`;
      if (mfaOpen) setMfaError(detail);
      else toast({ title: "Decision failed", description: detail, tone: "error" });
      return;
    }
    const msg = err instanceof Error ? err.message : "Unexpected error.";
    if (mfaOpen) setMfaError(msg);
    else toast({ title: "Decision failed", description: msg, tone: "error" });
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
        description="Review an optimized plan and record a signed decision. Approvals are MFA-gated and bound to the plan's output hash, so a stale plan can't be approved. Every action is appended to a tamper-evident audit log."
      />

      {!canApprove ? (
        <div className="mb-5 flex items-start gap-2 rounded-xl border border-signal-amber/30 bg-signal-amber/10 px-4 py-2.5 text-sm text-[#7A5200]">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-signal-amber" />
          <span>
            You're signed in as <strong>{titleCase(user?.role ?? "")}</strong>. You can review plans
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
                <Field label="Optimization run ID" className="flex-1">
                  <Input
                    value={runIdInput}
                    onChange={(e) => setRunIdInput(e.target.value.replace(/\D/g, ""))}
                    inputMode="numeric"
                    placeholder="e.g. 2041"
                    onKeyDown={(e) => e.key === "Enter" && loadRun()}
                  />
                </Field>
                <Button onClick={loadRun} disabled={loading || !runIdInput}>
                  <FileSearch className="h-4 w-4" /> Load
                </Button>
              </div>

              {loadError ? <p className="mt-3 text-sm text-signal-red">{loadError}</p> : null}

              {run ? (
                <div className="mt-4 space-y-4">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-line bg-paper px-4 py-3">
                    <div>
                      <p className="eyebrow">Run</p>
                      <p className="tabular font-medium text-ink">#{run.run_id}</p>
                    </div>
                    <div>
                      <p className="eyebrow">Status</p>
                      <StatusBadge status={run.status} />
                    </div>
                    <div>
                      <p className="eyebrow">Horizon</p>
                      <p className="text-sm text-ink">{titleCase(run.horizon_type ?? "—")}</p>
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="eyebrow flex items-center gap-1">
                        <Fingerprint className="h-3 w-3" /> Output hash
                      </p>
                      <p className="tabular truncate text-sm text-ink" title={run.output_hash ?? undefined}>
                        {run.output_hash ?? "—"}
                      </p>
                    </div>
                  </div>

                  {canApprove ? (
                    mode ? (
                      <div className="rounded-xl border border-line p-4">
                        <Field label={mode === "modify" ? "Modification request" : "Reason for rejection"}>
                          <Textarea
                            autoFocus
                            value={note}
                            onChange={(e) => setNote(e.target.value)}
                            placeholder={
                              mode === "modify"
                                ? "Describe the change the planner should make…"
                                : "Explain why this plan is rejected…"
                            }
                          />
                        </Field>
                        <div className="mt-3 flex justify-end gap-2">
                          <Button variant="ghost" onClick={() => setMode(null)} disabled={busy}>
                            Cancel
                          </Button>
                          <Button
                            variant={mode === "reject" ? "danger" : "primary"}
                            onClick={() => submitDecision(mode, { note })}
                            disabled={busy || !note.trim()}
                          >
                            {busy ? "Recording…" : mode === "modify" ? "Send back for changes" : "Reject plan"}
                          </Button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        <Button onClick={onApproveClick} disabled={busy}>
                          <Stamp className="h-4 w-4" /> Approve…
                        </Button>
                        <Button variant="outline" onClick={() => setMode("modify")} disabled={busy}>
                          Request modification
                        </Button>
                        <Button variant="outline" onClick={() => setMode("reject")} disabled={busy}>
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

        <AuditPanel />
      </div>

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

function AuditPanel() {
  const { toast } = useToast();
  const log = useAsync<AuditEntry[]>(() => getAuditLog(), []);
  const [verifying, setVerifying] = useState(false);
  const [intact, setIntact] = useState<boolean | null>(null);

  async function verify() {
    setVerifying(true);
    try {
      const res = await api.verifyAudit();
      setIntact(res.intact);
      toast({
        title: res.intact ? "Audit log verified" : "Audit log broken",
        description: res.intact
          ? "The hash chain is intact — no tampering detected."
          : "The hash chain failed verification.",
        tone: res.intact ? "success" : "error",
      });
    } catch (err) {
      toast({
        title: "Couldn't verify",
        description:
          err instanceof ApiError && err.status === 403
            ? "Verification requires the auditor or approver role."
            : err instanceof Error
              ? err.message
              : "Verification failed.",
        tone: "error",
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
          <p className="mt-0.5 text-sm text-steel">SHA-256 hash-chained · tamper-evident</p>
        </div>
        <Button variant="outline" size="sm" onClick={verify} disabled={verifying}>
          <BadgeCheck className="h-4 w-4" /> {verifying ? "Verifying…" : "Verify"}
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        {intact != null ? (
          <div
            className={
              "flex items-center gap-2 rounded-xl border px-3 py-2 text-sm " +
              (intact
                ? "border-signal-green/30 bg-signal-green/10 text-signal-green"
                : "border-signal-red/30 bg-signal-red/10 text-signal-red")
            }
          >
            {intact ? <ShieldCheck className="h-4 w-4" /> : <ShieldX className="h-4 w-4" />}
            {intact ? "Chain intact — verified against GET /audit/verify." : "Chain verification failed."}
          </div>
        ) : null}

        {USING_MOCK.auditLog ? (
          <p className="text-[11px] text-steel">
            Entry list is preview data — <code className="tabular">GET /audit/verify</code> is live, a
            paginated <code className="tabular">GET /audit/log</code> is not yet exposed.
          </p>
        ) : null}

        {log.loading ? (
          <SkeletonRows rows={5} cols={2} />
        ) : log.error ? (
          <ErrorState error={log.error} onRetry={log.reload} />
        ) : (log.data?.length ?? 0) === 0 ? (
          <EmptyState title="No audit entries" icon={Link2} />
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
                      <p className="font-medium text-ink">{titleCase(e.action)}</p>
                      <p className="text-xs text-steel">
                        {e.entity} · {fmtDateTime(e.timestamp)}
                      </p>
                    </TD>
                    <TD className="text-sm">{e.actor_id}</TD>
                    <TD>
                      <span
                        className="tabular text-xs text-rail-dark"
                        title={`entry ${e.entry_hash}\nprev  ${e.prev_hash ?? "∅ (genesis)"}`}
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
  return d === "approve" ? "approved" : d === "reject" ? "rejected" : "sent back for modification";
}
