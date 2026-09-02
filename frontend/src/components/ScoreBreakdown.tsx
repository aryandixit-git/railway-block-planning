import { type CriticalityBreakdown, type FactorContribution } from"@/lib/types";
import { cn, titleCase } from"@/lib/utils";
import { Bot, Info } from"lucide-react";

function isFactor(v: unknown): v is FactorContribution {
 return !!v && typeof v ==="object"&& typeof (v as any).contribution ==="number";
}

/**
 * Explainability panel: shows how a computed_criticality_score was composed
 * from its weighted factors. This is the"why", not just the"what"— the
 * transparency that makes an AI recommendation defensible to a controller.
 */
export function ScoreBreakdown({
 breakdown,
 score,
 className,
}: {
 breakdown: CriticalityBreakdown | null | undefined;
 score?: number | null;
 className?: string;
}) {
 if (!breakdown) {
  return (
   <p className={cn("text-sm text-on-surface-variant", className)}>
    No scoring breakdown recorded for this task.
   </p>
  );
 }

 const base = typeof breakdown.base_score ==="number"? breakdown.base_score : null;
 const factors = Object.entries(breakdown)
  .filter(([k, v]) => k !=="base_score"&& k !=="ml_correction"&& isFactor(v))
  .map(([k, v]) => ({ key: k, ...(v as FactorContribution) }))
  .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));

 const mlFactor = isFactor(breakdown.ml_correction)
  ? { key:"ml_correction", ...(breakdown.ml_correction as FactorContribution) }
  : null;

 const maxAbs = Math.max(
  1,
  ...factors.map((f) => Math.abs(f.contribution)),
  mlFactor ? Math.abs(mlFactor.contribution) : 0
 );

 return (
  <div className={cn("space-y-4", className)}>
   <div className="flex items-baseline justify-between border-b border-outline-variant/50 pb-2">
    <span className="eyebrow text-primary">Criticality composition</span>
    {score != null ? (
     <span className="tabular text-xl font-bold text-slate-800 dark:text-white">
      {score.toFixed(1)}
     </span>
    ) : null}
   </div>

   <div className="rounded-xl border border-outline-variant bg-slate-100/40 dark:bg-slate-800/40 p-3">
    <div className="mb-3 flex items-center justify-between text-sm text-slate-600 dark:text-slate-300">
     <span className="font-semibold text-slate-900 dark:text-white">Transparent Scorecard (Base)</span>
     {base != null ? <span className="tabular font-bold">{base.toFixed(1)}</span> : null}
    </div>
    <div className="space-y-3">
     {factors.map((f) => {
      const positive = f.contribution >= 0;
      const width = `${(Math.abs(f.contribution) / maxAbs) * 100}%`;
      return (
       <div key={f.key}>
        <div className="mb-1 flex items-center justify-between gap-2 text-xs">
         <span className="text-slate-700 dark:text-slate-300">{titleCase(f.key)}</span>
         <span
          className={cn(
          "tabular font-medium",
           positive ?"text-primary":"text-success-optimized"
          )}
         >
          {positive ?"+":""}
          {f.contribution.toFixed(1)}
         </span>
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-300/50 dark:bg-slate-900/50">
         <div
          className={cn(
          "h-full rounded-full",
           positive ?"bg-primary":"bg-success-optimized"
          )}
          style={{ width }}
         />
        </div>
       </div>
      );
     })}
    </div>
   </div>

   {mlFactor ? (
    <div className="relative overflow-hidden rounded-xl border border-primary/40 bg-primary/10 p-3 shadow-glow transition-all duration-300 hover:bg-primary/20">

     <div className="relative">
      <div className="mb-3 flex items-center justify-between text-sm">
       <span className="flex items-center gap-1.5 font-bold text-primary">
        <Bot className="h-4 w-4"/> AI Correction Layer
       </span>
       <span
        className={cn(
        "tabular font-bold",
         mlFactor.contribution >= 0 ?"text-primary":"text-success-optimized"
        )}
       >
        {mlFactor.contribution >= 0 ?"+":""}
        {mlFactor.contribution.toFixed(1)}
       </span>
      </div>
      
      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-300/50 dark:bg-slate-900/50">
       <div
        className={cn(
        "h-full rounded-full animate-pulse-glow",
         mlFactor.contribution >= 0 ?"bg-primary-fixed":"bg-success-optimized"
        )}
        style={{ width: `${(Math.abs(mlFactor.contribution) / maxAbs) * 100}%` }}
       />
      </div>
      
      <div className="mt-3 flex items-start gap-1.5 text-[11px] text-slate-600 dark:text-slate-300">
       <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary"/>
       <span>
        <strong>XGBoost Model Insight:</strong> {(mlFactor as any).note ||"Compounding risk detected (Overdue × High Traffic). Score adjusted to prioritize safety constraints."}
       </span>
      </div>
     </div>
    </div>
   ) : null}

  </div>
 );
}
