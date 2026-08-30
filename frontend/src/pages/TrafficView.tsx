import * as React from "react";
import { ArrowRight, FlaskConical, RefreshCw, Route, Shuffle, TrainFront } from "lucide-react";
import { PageHeader } from "@/components/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, SkeletonRows } from "@/components/ui/empty";
import { useAsync } from "@/lib/hooks";
import { getTrafficRecommendations, USING_MOCK } from "@/lib/mock";
import type { TrafficRecommendation, TrafficResponseType } from "@/lib/types";
import { fmtDateTime, isDoubleLine } from "@/lib/utils";

const TYPE_META: Record<
  TrafficResponseType,
  { tone: React.ComponentProps<typeof Badge>["tone"]; label: string }
> = {
  reroute: { tone: "rail", label: "Reroute" },
  reschedule: { tone: "amber", label: "Reschedule" },
  proceed: { tone: "green", label: "Proceed" },
};

export function TrafficView() {
  const recs = useAsync<TrafficRecommendation[]>(() => getTrafficRecommendations(), []);

  return (
    <>
      <PageHeader
        eyebrow="Traffic response"
        title="Traffic View"
        description="For each planned block, how the modelled traffic should respond — reroute onto the opposite track (double-line), reschedule around the window (single-line), or proceed unaffected."
        actions={
          <Button variant="outline" size="sm" onClick={recs.reload} disabled={recs.loading}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </Button>
        }
      />

      {USING_MOCK.traffic ? (
        <div className="mb-5 flex items-start gap-2 rounded-xl border border-signal-blue/30 bg-signal-blue/5 px-4 py-2.5 text-sm text-signal-blue">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            Preview data. Member 2's traffic engine logic exists but isn't exposed as an endpoint yet
            — this view is wired to a mock adapter and will switch to <code className="tabular">GET /traffic/recommendations</code> once it lands.
          </span>
        </div>
      ) : null}

      {recs.loading ? (
        <SkeletonRows rows={4} cols={2} />
      ) : recs.error ? (
        <ErrorState error={recs.error} onRetry={recs.reload} />
      ) : (recs.data?.length ?? 0) === 0 ? (
        <EmptyState title="No traffic recommendations" icon={Route} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {recs.data!.map((r) => (
            <RecommendationCard key={r.block_id} rec={r} />
          ))}
        </div>
      )}
    </>
  );
}

function RecommendationCard({ rec }: { rec: TrafficRecommendation }) {
  const meta = TYPE_META[rec.recommendation_type];
  const double = isDoubleLine(rec.corridor_type);
  return (
    <Card>
      <CardHeader>
        <div>
          <div className="flex items-center gap-2">
            <CardTitle>
              <span className="tabular">Block {rec.block_id}</span>
            </CardTitle>
            <Badge tone={meta.tone}>{meta.label}</Badge>
          </div>
          <p className="mt-0.5 text-sm text-steel">
            {rec.section_name ?? `Section ${rec.section_id}`} ·{" "}
            <span className={double ? "text-rail-dark" : "text-steel"}>
              {double ? "Double-line" : "Single-line"}
            </span>
          </p>
        </div>
        <div className="text-right text-xs text-steel">
          <p className="tabular">{fmtDateTime(rec.window.start)}</p>
          <p className="tabular">→ {fmtDateTime(rec.window.end)}</p>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-ink">{rec.details.reason}</p>

        {rec.affected_train_ids.length > 0 ? (
          <div>
            <p className="eyebrow mb-1.5">Affected trains</p>
            <div className="flex flex-wrap gap-1.5">
              {rec.affected_train_ids.map((id) => (
                <span
                  key={id}
                  className="inline-flex items-center gap-1 rounded-md border border-line bg-paper px-1.5 py-0.5 text-xs"
                >
                  <TrainFront className="h-3 w-3 text-steel" />
                  <span className="tabular">{id}</span>
                </span>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-sm text-signal-green">No train action required.</p>
        )}

        {rec.details.reroutes && rec.details.reroutes.length > 0 ? (
          <div>
            <p className="eyebrow mb-1.5 flex items-center gap-1">
              <Shuffle className="h-3.5 w-3.5" /> Reroutes
            </p>
            <div className="space-y-1">
              {rec.details.reroutes.map((rr) => (
                <div key={rr.train_id} className="flex items-center gap-2 text-sm">
                  <span className="tabular text-ink">{rr.train_id}</span>
                  <span className="tabular text-steel">route {rr.from_route_id}</span>
                  <ArrowRight className="h-3.5 w-3.5 text-steel" />
                  <span className="tabular font-medium text-rail-dark">route {rr.alternate_route_id}</span>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {rec.details.suggested_window ? (
          <div className="rounded-lg bg-paper px-3 py-2 text-sm">
            <span className="text-steel">Suggested window: </span>
            <span className="tabular text-ink">
              {fmtDateTime(rec.details.suggested_window.start)} → {fmtDateTime(rec.details.suggested_window.end)}
            </span>
            {rec.details.suggested_window.expected_conflicts != null ? (
              <span className="ml-2 text-steel">
                · {rec.details.suggested_window.expected_conflicts} expected conflicts
              </span>
            ) : null}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
