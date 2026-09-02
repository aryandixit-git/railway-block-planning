import { type LucideIcon } from"lucide-react";
import { cn } from"@/lib/utils";

/** A single KPI readout — big tabular value, quiet label, optional delta. */
export function MetricCard({
 label,
 value,
 unit,
 icon: Icon,
 delta,
 hint,
 className,
}: {
 label: string;
 value: string | number;
 unit?: string;
 icon?: LucideIcon;
 /** Signed improvement; positive is rendered green, negative red. */
 delta?: { value: number; suffix?: string; goodWhenNegative?: boolean } | null;
 hint?: string;
 className?: string;
}) {
 let deltaColor ="text-on-surface-variant";
 if (delta) {
  const good = delta.goodWhenNegative ? delta.value < 0 : delta.value > 0;
  if (delta.value !== 0) deltaColor = good ?"text-success-optimized":"text-safety-critical";
 }
 return (
  <div className={cn("panel px-4 py-3.5", className)}>
   <div className="flex items-center justify-between">
    <p className="eyebrow">{label}</p>
    {Icon ? <Icon className="h-4 w-4 text-on-surface-variant/60"aria-hidden /> : null}
   </div>
   <div className="mt-2 flex items-baseline gap-1.5">
    <span className="tabular text-2xl font-semibold text-on-surface">{value}</span>
    {unit ? <span className="text-sm text-on-surface-variant">{unit}</span> : null}
   </div>
   {(delta || hint) && (
    <div className="mt-1 flex items-center gap-2 text-xs">
     {delta ? (
      <span className={cn("tabular font-medium", deltaColor)}>
       {delta.value > 0 ?"+":""}
       {delta.value}
       {delta.suffix ??""}
      </span>
     ) : null}
     {hint ? <span className="text-on-surface-variant">{hint}</span> : null}
    </div>
   )}
  </div>
 );
}
