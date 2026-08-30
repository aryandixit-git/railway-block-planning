import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

/** Tailwind-aware className combiner (shadcn convention). */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function fmtDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString([], {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** Minutes -> compact "2h 30m". */
export function fmtDuration(min?: number | null): string {
  if (min == null) return "—";
  const h = Math.floor(min / 60);
  const m = Math.round(min % 60);
  if (h === 0) return `${m}m`;
  if (m === 0) return `${h}h`;
  return `${h}h ${m}m`;
}

export function pct(n?: number | null, digits = 0): string {
  if (n == null || isNaN(n)) return "—";
  return `${n.toFixed(digits)}%`;
}

export function num(n?: number | null, digits = 0): string {
  if (n == null || isNaN(n)) return "—";
  return n.toLocaleString(undefined, { maximumFractionDigits: digits });
}

/** First 8 chars of a hash for compact display; full value goes in title. */
export function shortHash(h?: string | null): string {
  if (!h) return "—";
  return h.length <= 12 ? h : `${h.slice(0, 8)}…`;
}

export function titleCase(s: string): string {
  return s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Corridor type strings vary by enum serialization; normalize by substring. */
export function isDoubleLine(corridor?: string | null): boolean {
  return !!corridor && /double|multi/i.test(corridor);
}

export type Aspect = "red" | "amber" | "green" | "blue" | "neutral";

/** Map a domain status to a signal aspect — used consistently everywhere. */
export function aspectForTaskStatus(status?: string): Aspect {
  switch ((status || "").toLowerCase()) {
    case "scheduled":
    case "approved":
    case "done":
    case "completed":
      return "green";
    case "pending":
    case "queued":
    case "running":
    case "modification_requested":
      return "amber";
    case "rejected":
    case "failed":
    case "blocked":
      return "red";
    default:
      return "neutral";
  }
}

export function isSafetyFlagged(sc?: Record<string, unknown> | null): boolean {
  if (!sc) return false;
  return (
    sc["safety_flagged"] === true ||
    String(sc["class"] ?? "").toLowerCase() === "safety_flagged"
  );
}

export function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}
