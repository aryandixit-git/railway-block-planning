import * as React from"react";
import { ArrowRight, RefreshCw, Route, Shuffle, TrainFront, Clock, AlertTriangle } from"lucide-react";
import { PageHeader } from"@/components/PageHeader";
import { Badge } from"@/components/ui/badge";
import { Button } from"@/components/ui/button";
import { EmptyState, ErrorState, SkeletonRows } from"@/components/ui/empty";
import { useAsync } from"@/lib/hooks";
import { getTrafficRecommendations } from"@/lib/api";
import type { TrafficRecommendation, TrafficResponseType } from"@/lib/types";
import { cn, fmtDateTime, isDoubleLine } from"@/lib/utils";

const TYPE_META: Record<
 TrafficResponseType,
 { tone: React.ComponentProps<typeof Badge>["tone"]; label: string; bg: string; border: string; icon: any }
> = {
 reroute: { tone:"rail", label:"Reroute", bg:"bg-primary/10", border:"border-primary/30", icon: Shuffle },
 reschedule: { tone:"secondary", label:"Reschedule", bg:"bg-secondary/10", border:"border-secondary/30", icon: Clock },
 proceed: { tone:"green", label:"Proceed Unaffected", bg:"bg-success-optimized/10", border:"border-signal-green/30", icon: Route },
};

export function TrafficView() {
 const recs = useAsync<TrafficRecommendation[]>(() => getTrafficRecommendations(), []);

 return (
  <>
   <PageHeader
    eyebrow="Traffic Intelligence"
    title="Traffic Rerouting"
    description="AI-generated traffic responses for each planned block. Visualizes how trains are actively shifted between tracks on double-lines or safely rescheduled on single-lines."
    actions={
     <Button variant="outline"size="sm"onClick={recs.reload} disabled={recs.loading} className="border-primary/30 text-primary hover:bg-primary/10 hover:text-primary">
      <RefreshCw className={cn("h-4 w-4", recs.loading &&"animate-spin")} /> Refresh
     </Button>
    }
   />

   {recs.loading ? (
    <SkeletonRows rows={4} cols={2} />
   ) : recs.error ? (
    <ErrorState error={recs.error} onRetry={recs.reload} />
   ) : (recs.data?.length ?? 0) === 0 ? (
    <EmptyState title="No traffic recommendations"icon={Route} />
   ) : (
    <div className="grid gap-6 lg:grid-cols-2">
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
 const Icon = meta.icon;
 // Corridor type belongs to the section, not to the recommendation: a double-line
 // still gets rescheduled when the parallel line is already occupied. Read it off
 // the payload instead of inferring it from the response type.
 const label =
  rec.recommendation_type ==="proceed"
   ? meta.label
   : `${meta.label} (${double ?"Double-Line":"Single-Line"})`;

 return (
  <div className={cn("panel p-5 border transition-all duration-300 hover:shadow-glow", meta.bg, meta.border)}>
   <div className="flex items-start justify-between border-b border-outline-variant/50 pb-4 mb-4">
    <div>
     <div className="flex items-center gap-2 mb-1">
      <h3 className="text-xl font-bold text-on-surface">
       <span className="tabular text-primary">Block {rec.block_id}</span>
      </h3>
      <Badge tone={meta.tone} className="shadow-sm shadow-current/20">
       <Icon className="h-3 w-3 mr-1"/> {label}
      </Badge>
     </div>
     <p className="text-sm text-on-surface-variant">
      {rec.section_name ?? `Section ${rec.section_id}`} ·{""}
      <span className={double ?"text-primary":"text-secondary"}>
       {double ?"Double-line Corridor":"Single-line Corridor"}
      </span>
     </p>
    </div>
    <div className="text-right text-xs font-mono text-on-surface-variant bg-surface-container p-2 rounded-lg border border-outline-variant/40">
     <p>{fmtDateTime(rec.window.start)}</p>
     <p className="text-primary opacity-80 mt-1">↓</p>
     <p>{fmtDateTime(rec.window.end)}</p>
    </div>
   </div>
   
   <div className="space-y-5">
    <div className="flex items-start gap-3">
     <AlertTriangle className="h-5 w-5 text-on-surface-variant shrink-0 mt-0.5"/>
     <p className="text-sm text-on-surface leading-relaxed">
      <strong>AI Logic:</strong> {rec.details.reason}
     </p>
    </div>

    {rec.affected_train_ids.length > 0 ? (
     <div className="bg-surface-container rounded-xl p-3 border border-outline-variant/20">
      <p className="eyebrow mb-2 text-on-surface-variant">Affected Trains Intercepted</p>
      <div className="flex flex-wrap gap-2">
       {rec.affected_train_ids.map((id) => (
        <span
         key={id}
         className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-2 py-1 text-xs font-semibold text-primary"
        >
         <TrainFront className="h-3.5 w-3.5"/>
         <span className="tabular">{id}</span>
        </span>
       ))}
      </div>
     </div>
    ) : (
     <p className="text-sm font-semibold text-success-optimized flex items-center gap-2">
      <Route className="h-4 w-4"/> No train action required. Traffic flows normally.
     </p>
    )}

    {rec.details.reroutes && rec.details.reroutes.length > 0 ? (
     <div>
      <p className="eyebrow mb-2 flex items-center gap-1.5 text-primary">
       <Shuffle className="h-4 w-4"/> Reroute Execution Flow
      </p>
      <div className="space-y-2">
       {rec.details.reroutes.map((rr) => (
        <div key={rr.train_id} className="flex items-center justify-between text-sm bg-surface-container p-2.5 rounded-lg border border-primary/20 relative overflow-hidden">
         <div className="absolute left-0 top-0 bottom-0 w-1 bg-primary"/>
         <span className="flex items-center gap-2 tabular font-semibold text-on-surface pl-2">
          <TrainFront className="h-4 w-4 text-primary"/> {rr.train_id}
         </span>
         <div className="flex items-center gap-3">
          <span className="tabular text-safety-critical line-through opacity-70">Line {rr.from_route_id}</span>
          <ArrowRight className="h-4 w-4 text-primary animate-pulse-glow"/>
          <span className="tabular font-bold text-success-optimized">Line {rr.alternate_route_id}</span>
         </div>
        </div>
       ))}
      </div>
     </div>
    ) : null}

    {rec.details.suggested_window ? (
     <div className="rounded-xl bg-secondary/10 border border-secondary/30 px-4 py-3 text-sm">
      <p className="text-secondary font-semibold mb-1 flex items-center gap-1.5">
       <Clock className="h-4 w-4"/> Reschedule Recommendation
      </p>
      <div className="flex items-center gap-2 tabular font-mono text-on-surface mt-2">
       <span className="bg-surface-container px-2 py-1 rounded">{fmtDateTime(rec.details.suggested_window.start)}</span>
       <ArrowRight className="h-3 w-3 text-secondary"/>
       <span className="bg-surface-container px-2 py-1 rounded">{fmtDateTime(rec.details.suggested_window.end)}</span>
      </div>
      {rec.details.suggested_window.expected_conflicts != null ? (
       <p
        className={cn(
        "mt-2 text-xs font-medium",
         rec.details.suggested_window.expected_conflicts === 0
          ?"text-success-optimized"
          :"text-safety-critical"
        )}
       >
        {rec.details.suggested_window.expected_conflicts === 0
         ?"Conflict-free window — no scheduled service overlaps the shifted block."
         : `⚠️ ${rec.details.suggested_window.expected_conflicts} scheduled service(s) still overlap this window — the lowest count available.`}
       </p>
      ) : null}
     </div>
    ) : null}
   </div>
  </div>
 );
}
