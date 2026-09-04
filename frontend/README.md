# Block Planning Console — Frontend (Member 3)

The operator-facing dashboard for the SIH26027 Unified Block Planning System.
React + TypeScript + Vite, styled as a **signalling console**: cool paper-white,
railway-navy ink, one teal accent, and signal-aspect colours used *semantically*
only (a red pill always means "rejected/critical", never decoration).

> **Decision-support only.** This UI presents optimizer output, simulation results,
> and audit records for a human to act on. It never controls signalling,
> interlocking, or routing, and every figure it shows is produced by the backend or
> the simulation — nothing is hard-coded in the UI. All data is synthetic.

---

## The five views (Member 3 scope)

| Route | View | What it shows | Backend |
|---|---|---|---|
| `/planner` | **Maintenance Planner** | Cross-system (TMS/SMMS/TDMS) backlog ranked by criticality; click a task to see the score *broken down* by factor (explainability). Create new requests. | live |
| `/network` | **Network Overview** | Section/track/block topology, a berth-board occupancy timeline of block windows, routes, and an optional Leaflet map. | live |
| `/traffic` | **Traffic View** | Per-block traffic response — reroute (double-line), reschedule (single-line), or proceed — with affected trains. | **mock** |
| `/optimization` | **Optimization** | Run the CP-SAT optimizer, then simulate the plan vs a first-come baseline; KPI cards + baseline-vs-optimized bar chart. | live opt · live sim · **mock** plan schedule |
| `/approvals` | **Approvals & Audit** | Load a run, record an MFA-gated, hash-bound decision; verify the tamper-evident audit chain. | live decision + verify · **mock** log list |

All views are fully wired to the live FastAPI backend. No mock adapters remain.

---

## Run it

The frontend talks to Member 1's FastAPI backend on `:8000`.

```bash
cd frontend
npm install
npm run dev            # Vite dev server on http://localhost:5173
```

`npm run dev` proxies `/api/*` to `http://localhost:8000` (stripping the `/api`
prefix — see `vite.config.ts`), and every backend call rides that prefix, including
`GET /audit/verify` (requested as `/api/audit/verify`). So start the backend first
(repo root: `docker compose -f infra/docker-compose.yml up`, or run uvicorn
locally). To point at a different API, set `VITE_API_BASE_URL` in
`frontend/.env.local` (override the dev proxy target with `VITE_PROXY_TARGET`).

```bash
npm run build          # tsc -b && vite build  -> dist/
npm run typecheck      # tsc -b --noEmit
npm run preview        # serve the production build
```

**Sign in** with a seeded account from Member 1's fixtures. Approvals require the
`approver` role *and* MFA (step-up TOTP); other roles can review and verify but not
record decisions. The split runs the other way too — separation of duties keeps
`approver` off the write paths a planner owns (`POST /maintenance`,
`POST /optimization/run`, `POST /simulation/run`), so it can read every plan but not
produce the one it signs. `RoleNotice` renders that limit next to each disabled
control, mirroring the backend's `require_role(...)` list.

---

## Architecture

```
src/
  lib/
    api.ts       fetch wrapper: Bearer injection, 401->clear token, ApiError,
                 pollRun() for async optimize/sim jobs
    auth.tsx     AuthProvider/useAuth: JWT in memory+sessionStorage, /auth/me
                 session restore, role gate (hasRole)
    types.ts     the shared API shapes (mirrors backend schemas.py)
    mock.ts      the ONLY place mock data lives; each export names the endpoint
                 that will replace it (USING_MOCK flags)
    hooks.ts     useAsync() — data/error/loading/reload with race-guarding
    utils.ts     cn(), formatters, aspect mapping, safety-flag helper
  components/
    ui/          shadcn-style primitives on Radix (button, card, dialog, table,
                 tabs, select, input, badge, toast, spinner, empty)
    Layout, PageHeader, StatusBadge, MetricCard, ScoreBreakdown,
    OccupancyTimeline (the signature berth-board), NetworkMap (lazy Leaflet),
    LoginForm, MfaDialog
  pages/         the five views above
```

**Design tokens** live in `tailwind.config.js` (`ink`, `steel`, `paper`, `panel`,
`line`, `rail{,-dark,-light}`, `signal-{red,amber,green,blue}`). Note: only `rail`
has `-dark`/`-light` variants; signal colours do not.

---

## Integrity & safety details worth demoing

- **Stale-plan guard.** Approving sends `expected_output_hash`; if the plan's hash
  changed since it was loaded, the backend returns `409` and the UI forces a reload
  before you can approve — you can never sign a plan you didn't actually see.
- **Step-up MFA.** Only the *approve* action is MFA-gated (the one that commits a
  plan), collected via `MfaDialog`; a bad code returns `401` and is surfaced inline.
- **Explainable ranking.** `ScoreBreakdown` renders the criticality factors and
  weights the backend returned — the priority is never a black box.
- **Tamper-evident audit.** "Verify" calls the live `GET /audit/verify` and reports
  whether the SHA-256 hash chain is intact.

---

## Verification note

This project is developed in a sandbox without network access, so `npm install` and
`tsc` cannot run here. In place of `tsc`, the frontend was checked with a static
import/export consistency pass (`resolves every internal @/ and relative import to a
real file with a matching export`, plus Tailwind-token and React-namespace checks).
Run `npm run typecheck` in a networked environment for the authoritative check.
