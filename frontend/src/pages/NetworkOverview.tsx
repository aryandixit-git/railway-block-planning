import { GitFork, Layers, MapPin, RefreshCw, TrainFront, Waypoints } from "lucide-react";
import { lazy, Suspense, useMemo, useState } from "react";
import { MetricCard } from "@/components/MetricCard";
import {
  OccupancyTimeline,
  type BarTone,
  type TimelineItem,
  type TimelineLane,
} from "@/components/OccupancyTimeline";
import { PageHeader } from "@/components/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/empty";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import * as api from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { Block } from "@/lib/types";
import { cn, fmtTime, isDoubleLine, titleCase } from "@/lib/utils";

const NetworkMap = lazy(() =>
  import("@/components/NetworkMap").then((m) => ({ default: m.NetworkMap }))
);

function statusTone(status: string): BarTone {
  const s = status.toLowerCase();
  if (/avail|clear|free/.test(s)) return "green";
  if (/maint|work|reserv/.test(s)) return "amber";
  if (/block|occup|closed|busy/.test(s)) return "red";
  return "steel";
}

export function NetworkOverview() {
  const sections = useAsync(() => api.getSections(), []);
  const blocks = useAsync<Block[]>(() => api.getBlocks(), []);
  const routes = useAsync(() => api.getRoutes(), []);
  const trains = useAsync(() => api.getTrains(), []);
  const [showMap, setShowMap] = useState(false);

  const routeSplit = useMemo(() => {
    const rs = routes.data ?? [];
    const dbl = rs.filter((r) => isDoubleLine(r.corridor_type)).length;
    return { double: dbl, single: rs.length - dbl, total: rs.length };
  }, [routes.data]);

  const trainSplit = useMemo(() => {
    const ts = trains.data ?? [];
    const pax = ts.filter((t) => t.train_category === "passenger").length;
    return { passenger: pax, goods: ts.length - pax, total: ts.length };
  }, [trains.data]);

  // Build the berth board from block time windows, when present.
  const board = useMemo(() => {
    const bs = blocks.data ?? [];
    const withTimes = bs.filter((b) => b.start_time && b.end_time);
    if (withTimes.length === 0) return null;

    const starts = withTimes.map((b) => new Date(b.start_time as string).getTime());
    const ends = withTimes.map((b) => new Date(b.end_time as string).getTime());
    const origin = Math.min(...starts);
    const horizonMin = Math.max(60, Math.ceil((Math.max(...ends) - origin) / 60000));

    const trackIds = Array.from(new Set(withTimes.map((b) => b.track_id))).sort((a, b) => a - b);
    const lanes: TimelineLane[] = trackIds.map((id) => ({ id, label: `Track ${id}` }));
    const items: TimelineItem[] = withTimes.map((b) => ({
      laneId: b.track_id,
      startMin: (new Date(b.start_time as string).getTime() - origin) / 60000,
      endMin: (new Date(b.end_time as string).getTime() - origin) / 60000,
      label: titleCase(b.availability_status),
      tone: statusTone(b.availability_status),
      detail: `${fmtTime(b.start_time)}–${fmtTime(b.end_time)}`,
    }));
    return { lanes, items, horizonMin, origin };
  }, [blocks.data]);

  // Fallback: per-track availability tally when blocks carry no time windows.
  const tally = useMemo(() => {
    const bs = blocks.data ?? [];
    const byTrack = new Map<number, Record<string, number>>();
    for (const b of bs) {
      const row = byTrack.get(b.track_id) ?? {};
      const key = titleCase(b.availability_status);
      row[key] = (row[key] ?? 0) + 1;
      byTrack.set(b.track_id, row);
    }
    return Array.from(byTrack.entries()).sort((a, b) => a[0] - b[0]);
  }, [blocks.data]);

  const anyLoading = sections.loading || blocks.loading || routes.loading || trains.loading;

  return (
    <>
      <PageHeader
        eyebrow="Infrastructure"
        title="Network Overview"
        description="Sections, tracks, and block occupancy across the modelled corridor. The berth board shows when each track's blocks are available or reserved."
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              sections.reload();
              blocks.reload();
              routes.reload();
              trains.reload();
            }}
            disabled={anyLoading}
          >
            <RefreshCw className={cn("h-4 w-4", anyLoading && "animate-spin")} /> Refresh
          </Button>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MetricCard label="Sections" value={sections.data?.length ?? "—"} icon={MapPin} />
        <MetricCard label="Blocks" value={blocks.data?.length ?? "—"} icon={Layers} />
        <MetricCard
          label="Routes"
          value={routeSplit.total || "—"}
          icon={GitFork}
          hint={routeSplit.total ? `${routeSplit.double} double · ${routeSplit.single} single` : undefined}
        />
        <MetricCard
          label="Trains"
          value={trainSplit.total || "—"}
          icon={TrainFront}
          hint={trainSplit.total ? `${trainSplit.passenger} pax · ${trainSplit.goods} goods` : undefined}
        />
      </div>

      <Card className="mb-6">
        <CardHeader>
          <div>
            <CardTitle>Block occupancy — berth board</CardTitle>
            <p className="mt-0.5 text-sm text-steel">One lane per track. Aspect colours carry availability.</p>
          </div>
          <div className="hidden items-center gap-3 text-xs text-steel sm:flex">
            <LegendDot tone="green" label="Available" />
            <LegendDot tone="amber" label="Reserved" />
            <LegendDot tone="red" label="Blocked" />
          </div>
        </CardHeader>
        <CardContent>
          {blocks.loading ? (
            <SkeletonRows rows={4} cols={1} />
          ) : blocks.error ? (
            <ErrorState error={blocks.error} onRetry={blocks.reload} />
          ) : board ? (
            <OccupancyTimeline lanes={board.lanes} items={board.items} horizonMin={board.horizonMin} />
          ) : tally.length > 0 ? (
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {tally.map(([trackId, counts]) => (
                <div key={trackId} className="rounded-xl border border-line p-3">
                  <p className="mb-2 text-sm font-medium text-ink">Track {trackId}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(counts).map(([status, n]) => (
                      <Badge key={status} tone={statusTone(status) === "green" ? "green" : statusTone(status) === "red" ? "red" : statusTone(status) === "amber" ? "amber" : "neutral"}>
                        {status}: {n}
                      </Badge>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState title="No blocks defined" description="Seed track blocks from the backend to populate the berth board." icon={Layers} />
          )}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Sections</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {sections.loading ? (
              <SkeletonRows rows={5} cols={2} />
            ) : sections.error ? (
              <ErrorState error={sections.error} onRetry={sections.reload} />
            ) : (sections.data?.length ?? 0) === 0 ? (
              <EmptyState title="No sections" icon={MapPin} />
            ) : (
              <Table>
                <THead>
                  <TR>
                    <TH className="w-16">ID</TH>
                    <TH>Name</TH>
                  </TR>
                </THead>
                <TBody>
                  {sections.data!.map((s) => (
                    <TR key={s.section_id}>
                      <TD className="tabular text-steel">{s.section_id}</TD>
                      <TD className="font-medium text-ink">{s.name}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Routes & corridors</CardTitle>
          </CardHeader>
          <CardContent>
            {routes.loading ? (
              <SkeletonRows rows={5} cols={2} />
            ) : routes.error ? (
              <ErrorState error={routes.error} onRetry={routes.reload} />
            ) : (routes.data?.length ?? 0) === 0 ? (
              <EmptyState title="No routes" icon={Waypoints} />
            ) : (
              <>
                <div className="mb-4 flex gap-2">
                  <Badge tone="rail">{routeSplit.double} double-line</Badge>
                  <Badge tone="neutral">{routeSplit.single} single-line</Badge>
                </div>
                <p className="text-sm text-steel">
                  Corridor type drives the traffic response: double-line sections can divert flow to
                  the opposite track during a block, while single-line sections must reschedule around
                  the window. See the Traffic View for per-block recommendations.
                </p>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle>Geographic view</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setShowMap((v) => !v)}>
            <MapPin className="h-4 w-4" /> {showMap ? "Hide map" : "Show map"}
          </Button>
        </CardHeader>
        <CardContent>
          {showMap ? (
            <Suspense fallback={<div className="skeleton h-[360px] rounded-xl" />}>
              <NetworkMap />
            </Suspense>
          ) : (
            <p className="text-sm text-steel">
              The synthetic dataset has no section coordinates, so the berth board above is the
              authoritative view. Open the map to see where live PostGIS geometry would render.
            </p>
          )}
        </CardContent>
      </Card>
    </>
  );
}

function LegendDot({ tone, label }: { tone: "green" | "amber" | "red"; label: string }) {
  const bg = tone === "green" ? "bg-signal-green" : tone === "amber" ? "bg-signal-amber" : "bg-signal-red";
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("h-2 w-2 rounded-full", bg)} />
      {label}
    </span>
  );
}
