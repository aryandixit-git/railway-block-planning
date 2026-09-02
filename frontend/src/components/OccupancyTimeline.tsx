import { Lock } from"lucide-react";
import { cn, fmtDuration } from"@/lib/utils";

export type BarTone ="rail"|"green"|"amber"|"red"|"blue"|"steel"|"secondary";

export interface TimelineLane {
 id: string | number;
 label: string;
 sublabel?: string;
}

export interface TimelineItem {
 laneId: string | number;
 startMin: number;
 endMin: number;
 label: string;
 tone?: BarTone;
 forced?: boolean;
 bundleId?: number | null;
 detail?: string;
}

const TONE_BAR: Record<BarTone, string> = {
 rail:"bg-primary/90 border-primary text-white",
 green:"bg-success-optimized/90 border-success-optimized text-white",
 amber:"bg-warning-impact/90 border-warning-impact text-[#3d2a00]",
 red:"bg-safety-critical/90 border-safety-critical text-white",
 blue:"bg-primary-fixed/90 border-primary text-on-primary-fixed",
 steel:"bg-outline-variant/80 border-outline text-on-surface",
 secondary:"bg-secondary/90 border-secondary text-on-secondary",
};

/**
 * Berth-board occupancy timeline — the signature view. Each lane is a track;
 * bars are maintenance windows (or blocks) placed against a shared time axis.
 * Reads like a control-room graph board: what's occupied, when, and whether a
 * window is locked (forced) or part of a co-scheduled bundle.
 */
export function OccupancyTimeline({
 lanes,
 items,
 horizonMin,
 hourStep = 2,
 className,
}: {
 lanes: TimelineLane[];
 items: TimelineItem[];
 /** Total width of the axis in minutes; defaults to the latest item end. */
 horizonMin?: number;
 hourStep?: number;
 className?: string;
}) {
 const maxEnd = Math.max(60, ...items.map((i) => i.endMin), horizonMin ?? 0);
 const horizon = horizonMin ?? Math.ceil(maxEnd / 60) * 60;
 const hours = Math.ceil(horizon / 60);
 const ticks: number[] = [];
 for (let h = 0; h <= hours; h += hourStep) ticks.push(h);

 const pct = (min: number) => `${(min / horizon) * 100}%`;

 return (
  <div className={cn("w-full", className)}>
   <div className="flex">
    {/* Lane label gutter */}
    <div className="w-32 shrink-0 pr-3">
     <div className="h-6"/>
     {lanes.map((lane) => (
      <div key={lane.id} className="flex h-11 flex-col justify-center border-t border-outline-variant">
       <span className="truncate text-sm font-medium text-on-surface">{lane.label}</span>
       {lane.sublabel ? (
        <span className="truncate text-[11px] text-on-surface-variant">{lane.sublabel}</span>
       ) : null}
      </div>
     ))}
    </div>

    {/* Scrollable Track area */}
    <div className="flex-1 overflow-x-auto pb-4 custom-scrollbar">
     <div className="relative"style={{ minWidth: `max(100%, ${hours * 60}px)` }}>
      {/* Hour axis */}
      <div className="relative h-6">
       {ticks.map((h) => (
        <div
         key={h}
         className="absolute top-0 -translate-x-1/2 whitespace-nowrap text-[11px] tabular font-medium text-on-surface-variant"
         style={{ left: pct(h * 60) }}
        >
         {h % 24 === 0 
          ? `Day ${h / 24 + 1} (${String(h).padStart(2,"0")}:00)` 
          : `${String(h).padStart(2,"0")}:00`}
        </div>
       ))}
      </div>

      {/* Gridlines behind lanes */}
      <div className="absolute inset-x-0 bottom-0 top-6">
       {ticks.map((h) => (
        <div
         key={h}
         className="absolute bottom-0 top-0 border-l border-outline-variant/60"
         style={{ left: pct(h * 60) }}
        />
       ))}
      </div>

      {lanes.map((lane) => {
       const laneItems = items.filter((i) => i.laneId === lane.id);
       return (
        <div key={lane.id} className="relative h-11 border-t border-outline-variant">
         {laneItems.map((it, idx) => {
          const tone = it.tone ??"rail";
          const width = Math.max(1.5, ((it.endMin - it.startMin) / horizon) * 100);
          return (
           <div
            key={idx}
            title={`${it.label} · ${fmtDuration(it.endMin - it.startMin)}${
             it.detail ? ` · ${it.detail}` :""
            }`}
            className={cn(
            "absolute top-1/2 flex h-7 -translate-y-1/2 items-center gap-1 overflow-hidden rounded-md border px-1.5 text-xs font-medium shadow-sm transition-transform hover:scale-[1.02] hover:z-10",
             TONE_BAR[tone],
             it.bundleId ?"ring-1 ring-inset ring-white/50":""
            )}
            style={{ left: pct(it.startMin), width: `${width}%` }}
           >
            {it.forced ? <Lock className="h-3 w-3 shrink-0 opacity-90"/> : null}
            <span className="truncate">{it.label}</span>
           </div>
          );
         })}
        </div>
       );
      })}
     </div>
    </div>
   </div>
  </div>
 );
}
