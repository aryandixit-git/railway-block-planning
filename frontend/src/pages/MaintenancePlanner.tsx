import * as React from "react";
import { AlertTriangle, ClipboardList, Clock, Plus, RefreshCw, ShieldAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { MetricCard } from "@/components/MetricCard";
import { PageHeader } from "@/components/PageHeader";
import { ScoreBreakdown } from "@/components/ScoreBreakdown";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/empty";
import { Field, Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { MaintenanceCreate, MaintenanceTask, SourceSystem } from "@/lib/types";
import { cn, fmtDuration, isSafetyFlagged, titleCase } from "@/lib/utils";

const SOURCE_TONE: Record<SourceSystem, React.ComponentProps<typeof Badge>["tone"]> = {
  TMS: "rail",
  SMMS: "ink",
  TDMS: "neutral",
};

export function MaintenancePlanner() {
  const ranked = useAsync<MaintenanceTask[]>(() => api.getRankedMaintenance(), []);
  const sections = useAsync(() => api.getSections(), []);
  const [selected, setSelected] = useState<MaintenanceTask | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const tasks = ranked.data ?? [];
  const maxScore = useMemo(
    () => Math.max(1, ...tasks.map((t) => t.computed_criticality_score ?? 0)),
    [tasks]
  );

  const stats = useMemo(() => {
    const safety = tasks.filter((t) => isSafetyFlagged(t.safety_constraints)).length;
    const overdue = tasks.filter((t) => (t.overdue_days ?? 0) > 0).length;
    const scored = tasks.filter((t) => t.computed_criticality_score != null);
    const avg =
      scored.length > 0
        ? scored.reduce((s, t) => s + (t.computed_criticality_score ?? 0), 0) / scored.length
        : null;
    return { total: tasks.length, safety, overdue, avg };
  }, [tasks]);

  const sectionName = (id: number) =>
    sections.data?.find((s) => s.section_id === id)?.name ?? `Section ${id}`;

  return (
    <>
      <PageHeader
        eyebrow="Backlog"
        title="Maintenance Planner"
        description="Cross-system maintenance requests (Track, Signal, Traction) ranked by a transparent criticality score. Select any task to see how its score was composed."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={ranked.reload} disabled={ranked.loading}>
              <RefreshCw className={cn("h-4 w-4", ranked.loading && "animate-spin")} /> Refresh
            </Button>
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" /> New request
            </Button>
          </>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MetricCard label="Open requests" value={stats.total} icon={ClipboardList} />
        <MetricCard
          label="Safety-flagged"
          value={stats.safety}
          icon={ShieldAlert}
          hint={stats.safety > 0 ? "Non-deferrable" : "None"}
        />
        <MetricCard label="Overdue" value={stats.overdue} icon={Clock} />
        <MetricCard
          label="Avg criticality"
          value={stats.avg != null ? stats.avg.toFixed(1) : "—"}
          icon={AlertTriangle}
        />
      </div>

      <Card>
        {ranked.loading ? (
          <SkeletonRows rows={6} cols={6} />
        ) : ranked.error ? (
          <ErrorState error={ranked.error} onRetry={ranked.reload} />
        ) : tasks.length === 0 ? (
          <EmptyState
            title="No maintenance requests yet"
            description="Create the first request, or seed the backlog from the backend fixtures."
            icon={ClipboardList}
          />
        ) : (
          <Table>
            <THead>
              <TR>
                <TH className="w-10">#</TH>
                <TH>Task</TH>
                <TH>Source</TH>
                <TH>Section</TH>
                <TH className="text-right">Duration</TH>
                <TH className="text-right">Overdue</TH>
                <TH className="w-40">Criticality</TH>
                <TH>Status</TH>
              </TR>
            </THead>
            <TBody>
              {tasks.map((t, i) => {
                const flagged = isSafetyFlagged(t.safety_constraints);
                const score = t.computed_criticality_score;
                return (
                  <TR
                    key={t.task_id}
                    className="cursor-pointer"
                    onClick={() => setSelected(t)}
                  >
                    <TD className="tabular text-steel">{i + 1}</TD>
                    <TD>
                      <div className="flex items-center gap-2">
                        <span className="tabular font-medium text-ink">#{t.task_id}</span>
                        {flagged ? (
                          <ShieldAlert className="h-3.5 w-3.5 text-signal-red" aria-label="Safety-flagged" />
                        ) : null}
                      </div>
                      <span className="text-xs text-steel">{titleCase(t.asset_type)}</span>
                    </TD>
                    <TD>
                      <Badge tone={SOURCE_TONE[t.source_system]}>{t.source_system}</Badge>
                    </TD>
                    <TD className="text-sm">{sectionName(t.section_id)}</TD>
                    <TD className="text-right tabular text-sm">{fmtDuration(t.estimated_duration)}</TD>
                    <TD className="text-right tabular text-sm">
                      {t.overdue_days > 0 ? (
                        <span className="text-signal-amber">{t.overdue_days}d</span>
                      ) : (
                        <span className="text-steel">—</span>
                      )}
                    </TD>
                    <TD>
                      {score != null ? (
                        <div className="flex items-center gap-2">
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-line/60">
                            <div
                              className="h-full rounded-full bg-rail"
                              style={{ width: `${(score / maxScore) * 100}%` }}
                            />
                          </div>
                          <span className="tabular w-9 text-right text-xs font-medium text-ink">
                            {score.toFixed(1)}
                          </span>
                        </div>
                      ) : (
                        <span className="text-xs text-steel">unscored</span>
                      )}
                    </TD>
                    <TD>
                      <StatusBadge status={t.status} />
                    </TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        )}
      </Card>

      <TaskDetailDialog
        task={selected}
        onClose={() => setSelected(null)}
        sectionName={sectionName}
      />

      <CreateTaskDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        sections={(sections.data ?? []).map((s) => ({ value: String(s.section_id), label: s.name }))}
        onCreated={() => {
          setCreateOpen(false);
          ranked.reload();
        }}
      />
    </>
  );
}

function TaskDetailDialog({
  task,
  onClose,
  sectionName,
}: {
  task: MaintenanceTask | null;
  onClose: () => void;
  sectionName: (id: number) => string;
}) {
  return (
    <Dialog open={!!task} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        {task ? (
          <>
            <DialogHeader>
              <DialogTitle>
                <span className="tabular">#{task.task_id}</span> · {titleCase(task.asset_type)}
              </DialogTitle>
              <DialogDescription>
                {sectionName(task.section_id)} · {task.source_system} · submitted priority{" "}
                {task.submitted_priority}
              </DialogDescription>
            </DialogHeader>

            <div className="grid grid-cols-3 gap-3 border-y border-line py-3 text-sm">
              <Meta label="Duration" value={fmtDuration(task.estimated_duration)} />
              <Meta label="Overdue" value={task.overdue_days > 0 ? `${task.overdue_days} d` : "—"} />
              <Meta label="Status" value={titleCase(task.status)} />
            </div>

            {isSafetyFlagged(task.safety_constraints) ? (
              <div className="mt-3 flex items-start gap-2 rounded-xl border border-signal-red/30 bg-signal-red/10 px-3 py-2 text-sm text-signal-red">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                <span>Safety-flagged — this task is non-deferrable under scheduling constraints.</span>
              </div>
            ) : null}

            <div className="mt-4">
              <ScoreBreakdown
                breakdown={task.criticality_breakdown}
                score={task.computed_criticality_score}
              />
            </div>

            {task.compatibility_group ? (
              <p className="mt-4 text-xs text-steel">
                Compatibility group{" "}
                <span className="tabular text-ink">{task.compatibility_group}</span> — eligible to be
                bundled with co-located work.
              </p>
            ) : null}
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className="mt-0.5 tabular text-ink">{value}</p>
    </div>
  );
}

const SOURCE_OPTIONS = [
  { value: "TMS", label: "TMS · Track" },
  { value: "SMMS", label: "SMMS · Signal" },
  { value: "TDMS", label: "TDMS · Traction" },
];

function CreateTaskDialog({
  open,
  onOpenChange,
  sections,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  sections: { value: string; label: string }[];
  onCreated: () => void;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    source_system: "TMS" as SourceSystem,
    asset_type: "",
    section_id: "",
    block_id: "",
    submitted_priority: "3",
    estimated_duration: "120",
    overdue_days: "0",
    compatibility_group: "",
  });

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const payload: MaintenanceCreate = {
        source_system: form.source_system,
        asset_type: form.asset_type.trim(),
        section_id: Number(form.section_id),
        block_id: form.block_id ? Number(form.block_id) : null,
        submitted_priority: Number(form.submitted_priority),
        estimated_duration: Number(form.estimated_duration),
        overdue_days: Number(form.overdue_days),
        compatibility_group: form.compatibility_group.trim() || null,
      };
      await api.createMaintenance(payload);
      toast({ title: "Request created", description: `${payload.asset_type} added to the backlog.`, tone: "success" });
      onCreated();
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? typeof err.detail === "string"
            ? err.detail
            : `Request failed (HTTP ${err.status}).`
          : "Could not create the request.";
      toast({ title: "Create failed", description: msg, tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>New maintenance request</DialogTitle>
          <DialogDescription>
            The backend computes the criticality score on ingest — you won't set it here.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={submit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Source system">
              <Select
                options={SOURCE_OPTIONS}
                value={form.source_system}
                onChange={set("source_system")}
              />
            </Field>
            <Field label="Asset type" hint="e.g. rail_weld, signal_relay">
              <Input value={form.asset_type} onChange={set("asset_type")} placeholder="rail_weld" required />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Section">
              <Select
                options={sections}
                value={form.section_id}
                onChange={set("section_id")}
                placeholder="Select a section"
                required
              />
            </Field>
            <Field label="Block ID" hint="optional">
              <Input value={form.block_id} onChange={set("block_id")} inputMode="numeric" placeholder="—" />
            </Field>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <Field label="Priority" hint="1 (low) – 5">
              <Input value={form.submitted_priority} onChange={set("submitted_priority")} inputMode="numeric" />
            </Field>
            <Field label="Duration (min)">
              <Input value={form.estimated_duration} onChange={set("estimated_duration")} inputMode="numeric" required />
            </Field>
            <Field label="Overdue (days)">
              <Input value={form.overdue_days} onChange={set("overdue_days")} inputMode="numeric" />
            </Field>
          </div>

          <Field label="Compatibility group" hint="optional — enables bundling with co-located work">
            <Input value={form.compatibility_group} onChange={set("compatibility_group")} placeholder="e.g. GZB-UP-12" />
          </Field>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy || !form.section_id || !form.asset_type}>
              {busy ? "Creating…" : "Create request"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
