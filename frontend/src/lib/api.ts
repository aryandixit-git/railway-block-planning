/*
  Typed fetch client for the Block Planning backend (FastAPI).
  Base URL comes from VITE_API_BASE_URL (default "/api", proxied by Vite to
  http://localhost:8000 in dev — see vite.config.ts).

  Auth model: the backend issues a short-lived (15 min) JWT access token from
  POST /auth/login. We keep it in memory and mirror it to sessionStorage so a
  page refresh doesn't drop the demo session; sessionStorage clears when the tab
  closes. NOTE: for production the recommended posture is an httpOnly refresh
  cookie rather than storing the access token in web-reachable storage — this is
  a deliberate demo tradeoff, not a pattern to ship.
*/

import type {
  ApprovalDecision,
  AuditEntry,
  Block,
  EmergencyEvent,
  MaintenanceCreate,
  MaintenanceTask,
  OptimizationResult,
  ResourceInfo,
  RouteInfo,
  RunAccepted,
  Section,
  TrafficRecommendation,
  Train,
  User,
} from "./types";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL as string) || "/api";

const TOKEN_KEY = "bpc.access_token";
let accessToken: string | null = safeGet(TOKEN_KEY);

function safeGet(k: string): string | null {
  try {
    return sessionStorage.getItem(k);
  } catch {
    return null;
  }
}
function safeSet(k: string, v: string | null) {
  try {
    if (v == null) sessionStorage.removeItem(k);
    else sessionStorage.setItem(k, v);
  } catch {
    /* storage unavailable (private mode) — fall back to in-memory only */
  }
}

export function setToken(token: string | null) {
  accessToken = token;
  safeSet(TOKEN_KEY, token);
}
export function getToken(): string | null {
  return accessToken;
}

/*
  Any request can come back 401 once the 15-minute access token ages out. Clearing
  the token isn't enough on its own — AuthProvider holds `user` in React state, so
  without a notification the shell keeps rendering and every panel just shows
  "Not authenticated". Subscribers here let it drop back to the login screen.
*/
const unauthorizedHandlers = new Set<() => void>();

/** Subscribe to 401s from any request. Returns an unsubscribe function. */
export function onUnauthorized(handler: () => void): () => void {
  unauthorizedHandlers.add(handler);
  return () => {
    unauthorizedHandlers.delete(handler);
  };
}

/** Error carrying HTTP status + parsed FastAPI `detail`, for UI branching. */
export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown, message?: string) {
    super(message || (typeof detail === "string" ? detail : `HTTP ${status}`));
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  /** Send as application/x-www-form-urlencoded (used by OAuth2 login). */
  form?: Record<string, string>;
  signal?: AbortSignal;
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;

  let body: BodyInit | undefined;
  if (opts.form) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    body = new URLSearchParams(opts.form).toString();
  } else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: opts.method || (body ? "POST" : "GET"),
      headers,
      body,
      signal: opts.signal,
    });
  } catch {
    throw new ApiError(0, null, `Network error reaching ${path}. Is the API running?`);
  }

  if (res.status === 401) {
    // Token expired/invalid — clear it and tell the auth context, so the app
    // returns to the login screen instead of leaving dead panels behind.
    const wasAuthenticated = accessToken != null;
    setToken(null);
    if (wasAuthenticated) unauthorizedHandlers.forEach((h) => h());
  }

  const text = await res.text();
  const data = text ? safeParse(text) : null;

  if (!res.ok) {
    const detail = (data && (data as any).detail) ?? data ?? text;
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

function safeParse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

// --- Auth ------------------------------------------------------------------

export async function login(username: string, password: string) {
  // OAuth2PasswordRequestForm expects form-encoded username/password.
  const token = await request<{ access_token: string; token_type: string; mfa_required: boolean }>(
    "/auth/login",
    { form: { username, password } }
  );
  setToken(token.access_token);
  return token;
}

export async function me(): Promise<User> {
  return request<User>("/auth/me");
}

export async function getMfaSetup(): Promise<{ uri: string; secret: string }> {
  return request<{ uri: string; secret: string }>("/auth/mfa-setup");
}

export function logout() {
  setToken(null);
}

// --- Catalog ---------------------------------------------------------------

export const getSections = () => request<Section[]>("/sections");
export const getBlocks = (trackId?: number) =>
  request<Block[]>(`/blocks${trackId != null ? `?track_id=${trackId}` : ""}`);
export const getTrains = () => request<Train[]>("/trains");
export const getRoutes = () => request<RouteInfo[]>("/routes");
export const getResources = () => request<ResourceInfo[]>("/resources");

// --- Maintenance -----------------------------------------------------------

export const getMaintenance = () => request<MaintenanceTask[]>("/maintenance");
export const getRankedMaintenance = () => request<MaintenanceTask[]>("/maintenance/ranked");
export const getMaintenanceTask = (id: number) =>
  request<MaintenanceTask>(`/maintenance/${id}`);
export const createMaintenance = (payload: MaintenanceCreate) =>
  request<MaintenanceTask>("/maintenance", { method: "POST", body: payload });

// --- Optimization (202 + poll) --------------------------------------------

export const startOptimization = (body: {
  horizon_type: "weekly" | "monthly";
  section_ids?: number[] | null;
  lock_first_hours?: number;
  // Event-triggered warm-start re-optimization (§6). Omit both for a cold solve.
  warm_start_from_run_id?: number;
  event?: EmergencyEvent;
}) => request<RunAccepted>("/optimization/run", { method: "POST", body });

export const getOptimization = (runId: number) =>
  request<OptimizationResult>(`/optimization/${runId}`);

// --- Simulation (202 + poll) ----------------------------------------------

export const startSimulation = (planId: number) =>
  request<RunAccepted>("/simulation/run", { method: "POST", body: { plan_id: planId } });

export const getSimulation = (runId: number) =>
  request<OptimizationResult>(`/simulation/${runId}`);

// --- Recommendations / approvals ------------------------------------------

export const approve = (runId: number, decision: ApprovalDecision) =>
  request<{ status: string; output_hash?: string }>(
    `/recommendations/${runId}/approve`,
    { method: "POST", body: decision }
  );

// --- Traffic ---------------------------------------------------------------

export const getTrafficRecommendations = () =>
  request<TrafficRecommendation[]>("/traffic/recommendations");

// --- Audit -----------------------------------------------------------------

export const verifyAudit = () => request<{ intact: boolean }>("/audit/verify");

export const getAuditLog = (limit = 100, offset = 0) =>
  request<AuditEntry[]>(`/audit/log?limit=${limit}&offset=${offset}`);

// --- Poll helper -----------------------------------------------------------

const TERMINAL = new Set([
  "done",
  "completed",
  "complete",
  "succeeded",
  "success",
  "failed",
  "error",
  "approved",
  "rejected",
]);

export function isTerminal(status?: string): boolean {
  return TERMINAL.has((status || "").toLowerCase());
}

/**
 * Poll a run getter until it reaches a terminal status.
 * onTick fires on every poll so the UI can show live status transitions.
 */
export async function pollRun(
  getter: (id: number) => Promise<OptimizationResult>,
  runId: number,
  opts: { intervalMs?: number; timeoutMs?: number; onTick?: (r: OptimizationResult) => void; signal?: AbortSignal } = {}
): Promise<OptimizationResult> {
  const interval = opts.intervalMs ?? 1200;
  const timeout = opts.timeoutMs ?? 120_000;
  const started = Date.now();
  while (true) {
    if (opts.signal?.aborted) throw new ApiError(0, null, "cancelled");
    const r = await getter(runId);
    opts.onTick?.(r);
    if (isTerminal(r.status)) return r;
    if (Date.now() - started > timeout) {
      throw new ApiError(0, null, `Run ${runId} did not finish within ${Math.round(timeout / 1000)}s`);
    }
    await new Promise((res) => setTimeout(res, interval));
  }
}
