import * as React from "react";
import { Badge } from "./ui/badge";
import { aspectForTaskStatus, titleCase, type Aspect } from "@/lib/utils";
import { cn } from "@/lib/utils";

const ASPECT_TO_TONE: Record<Aspect, React.ComponentProps<typeof Badge>["tone"]> = {
  green: "green",
  amber: "amber",
  red: "red",
  blue: "rail",
  neutral: "neutral",
};

const DOT: Record<Aspect, string> = {
  green: "bg-signal-green",
  amber: "bg-signal-amber",
  red: "bg-signal-red",
  blue: "bg-signal-blue",
  neutral: "bg-steel/50",
};

/** Status pill with a signal-aspect dot. `aspect` overrides status-derived color. */
export function StatusBadge({
  status,
  aspect,
  label,
  className,
}: {
  status?: string;
  aspect?: Aspect;
  label?: string;
  className?: string;
}) {
  const a = aspect ?? aspectForTaskStatus(status);
  return (
    <Badge tone={ASPECT_TO_TONE[a]} className={className}>
      <span className={cn("h-1.5 w-1.5 rounded-full", DOT[a])} aria-hidden />
      {label ?? titleCase(status ?? "unknown")}
    </Badge>
  );
}
