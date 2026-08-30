import { type CriticalityBreakdown, type FactorContribution } from "@/lib/types";
import { cn, titleCase } from "@/lib/utils";

function isFactor(v: unknown): v is FactorContribution {
  return !!v && typeof v === "object" && typeof (v as any).contribution === "number";
}

/**
 * Explainability panel: shows how a computed_criticality_score was composed
 * from its weighted factors. This is the "why", not just the "what" — the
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
      <p className={cn("text-sm text-steel", className)}>
        No scoring breakdown recorded for this task.
      </p>
    );
  }

  const base = typeof breakdown.base_score === "number" ? breakdown.base_score : null;
  const factors = Object.entries(breakdown)
    .filter(([k, v]) => k !== "base_score" && isFactor(v))
    .map(([k, v]) => ({ key: k, ...(v as FactorContribution) }))
    .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));

  const maxAbs = Math.max(1, ...factors.map((f) => Math.abs(f.contribution)));

  return (
    <div className={cn("space-y-3", className)}>
      <div className="flex items-baseline justify-between">
        <span className="eyebrow">Criticality composition</span>
        {score != null ? (
          <span className="tabular text-lg font-semibold text-ink">{score.toFixed(1)}</span>
        ) : null}
      </div>

      {base != null ? (
        <div className="flex items-center justify-between text-xs text-steel">
          <span>Base score</span>
          <span className="tabular">{base.toFixed(1)}</span>
        </div>
      ) : null}

      <div className="space-y-2.5">
        {factors.map((f) => {
          const positive = f.contribution >= 0;
          const width = `${(Math.abs(f.contribution) / maxAbs) * 100}%`;
          return (
            <div key={f.key}>
              <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-ink">{titleCase(f.key)}</span>
                <span
                  className={cn(
                    "tabular font-medium",
                    positive ? "text-rail-dark" : "text-signal-green"
                  )}
                >
                  {positive ? "+" : ""}
                  {f.contribution.toFixed(1)}
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-line/60">
                <div
                  className={cn("h-full rounded-full", positive ? "bg-rail" : "bg-signal-green")}
                  style={{ width }}
                />
              </div>
              {f.detail ? <p className="mt-1 text-[11px] text-steel">{f.detail}</p> : null}
            </div>
          );
        })}
        {factors.length === 0 ? (
          <p className="text-xs text-steel">Score recorded without per-factor detail.</p>
        ) : null}
      </div>
    </div>
  );
}
