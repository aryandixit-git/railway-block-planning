import { Lock } from "lucide-react";
import { cn, fmtDuration } from "@/lib/utils";

export type BarTone = "rail" | "green" | "amber" | "red" | "blue" | "steel";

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
  rail: "bg-rail/85 border-rail-dark text-white",
  green: "bg-signal-green/85 border-signal-green text-white",
  amber: "bg-signal-amber/90 border-signal-amber text-[#3d2a00]",
  red: "bg-signal-red/85 border-signal-red text-white",
  blue: "bg-signal-blue/85 border-signal-blue text-white",
  steel: "bg-steel/80 border-steel text-white",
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
          <div className="h-6" />
          {lanes.map((lane) => (
            <div key={lane.id} className="flex h-11 flex-col justify-center border-t border-line">
              <span className="truncate text-sm font-medium text-ink">{lane.label}</span>
              {lane.sublabel ? (
                <span className="truncate text-[11px] text-steel">{lane.sublabel}</span>
              ) : null}
            </div>
          ))}
        </div>

        {/* Track area */}
        <div className="relative min-w-0 flex-1">
          {/* Hour axis */}
          <div className="relative h-6">
            {ticks.map((h) => (
              <div
                key={h}
                className="absolute top-0 -translate-x-1/2 text-[10px] tabular text-steel/70"
                style={{ left: pct(h * 60) }}
              >
                {String(h).padStart(2, "0")}:00
              </div>
            ))}
          </div>

          {/* Gridlines behind lanes */}
          <div className="absolute inset-x-0 bottom-0 top-6">
            {ticks.map((h) => (
              <div
                key={h}
                className="absolute bottom-0 top-0 border-l border-line/60"
                style={{ left: pct(h * 60) }}
              />
            ))}
          </div>

          {lanes.map((lane) => {
            const laneItems = items.filter((i) => i.laneId === lane.id);
            return (
              <div key={lane.id} className="relative h-11 border-t border-line">
                {laneItems.map((it, idx) => {
                  const tone = it.tone ?? "rail";
                  const width = Math.max(1.5, ((it.endMin - it.startMin) / horizon) * 100);
                  return (
                    <div
                      key={idx}
                      title={`${it.label} · ${fmtDuration(it.endMin - it.startMin)}${
                        it.detail ? ` · ${it.detail}` : ""
                      }`}
                      className={cn(
                        "absolute top-1/2 flex h-7 -translate-y-1/2 items-center gap-1 overflow-hidden rounded-md border px-1.5 text-[11px] font-medium shadow-sm",
                        TONE_BAR[tone],
                        it.bundleId ? "ring-1 ring-inset ring-white/50" : ""
                      )}
                      style={{ left: pct(it.startMin), width: `${width}%` }}
                    >
                      {it.forced ? <Lock className="h-3 w-3 shrink-0 opacity-90" /> : null}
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
  );
}
