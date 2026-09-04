# Demo Script — Unified Block Planning System (SIH26027)

**Owner:** Member 3 (Frontend, Simulation & Demo) · **Runbook Phase 8**
**Length:** ~8 minutes · **Format:** live walkthrough of the console, backed by the
real backend + optimizer + SimPy simulation.

> **One-line framing to open with:** *"This is a decision-support console for railway
> block planning. It ranks cross-department maintenance transparently, optimizes a
> conflict-free plan, proves the plan is better than business-as-usual by simulation,
> and records every approval to a tamper-evident log. It never touches signalling —
> a human always decides. All data here is synthetic."*

---

## 0 · Pre-flight (before the audience is watching)

Do this 10 minutes early — it is the single biggest cause of a demo stalling.

```bash
# Terminal 1 — backend + Redis + Postgres/PostGIS
docker compose -f infra/docker-compose.yml up          # wait for "Application startup complete"
# (seed synthetic data if the DB is empty — see backend README)

# Terminal 2 — frontend
cd frontend && npm install && npm run dev              # http://localhost:5173
```

Checklist:

- [ ] `http://localhost:8000/docs` loads (backend up).
- [ ] `http://localhost:8000/audit/verify` returns `{"intact": true}`.
- [ ] Frontend login screen renders at `:5173`.
- [ ] You can log in as **two** accounts: a `planner` (for browsing) and an
      `approver` with **MFA enabled** (for the approval step). Have the approver's
      TOTP ready in your authenticator app.
- [ ] Note one **optimization run id** you'll approve, or plan to create one live.
- [ ] Screen scaled up (125–150%) so the audience can read IDs and hashes.

Fallback: if the backend won't come up, the three mock-backed views (Traffic, the
plan schedule board, audit log list) still render, and the **simulation runs
entirely offline** (`python -m simulation.corridor_sim`) — you can pivot to those.

---

## 1 · The problem (30 sec, on the login screen)

"Today, track, signalling, and traction maintenance are planned in three separate
systems — TMS, SMMS, TDMS — with priorities set by hand. Nobody sees the whole
corridor, so possessions collide with traffic and with each other. We unify the
backlog, rank it transparently, and optimize one conflict-free plan."

Sign in as the **planner**.

---

## 2 · Maintenance Planner — transparent ranking (90 sec) · `/planner`

- Point out the **KPI row**: open requests, safety-flagged (non-deferrable),
  overdue, average criticality.
- "These come from three source systems" — point at the **TMS/SMMS/TDMS** badges.
- "Priority isn't hand-set — it's computed." **Click a task** to open the detail,
  and walk through the **ScoreBreakdown**: safety class, urgency (overdue), traffic
  impact, each with its weight and contribution. *"The planner can see exactly why
  something ranked where it did — no black box."*
- Show a **safety-flagged** task and note it's non-deferrable.
- (Optional) **New request** → fill the form → it appears in the ranked list; the
  backend scored it on ingest.

**Talking point:** submitted priority is an *input signal only* — it never directly
sets the ranking (PRD FR2).

---

## 3 · Network Overview — the corridor at a glance (45 sec) · `/network`

- The **berth-board occupancy timeline**: lanes are tracks, bars are block windows,
  colour = source system. "This is how a controller reads occupancy — time across,
  tracks down."
- Sections/tracks/blocks and routes (single- vs double-line) — "double-line sections
  are the ones where we can reroute traffic instead of holding it."
- (Optional) toggle the **map** — loads Leaflet lazily; degrades to the schematic
  when the synthetic data has no geometry.

---

## 4 · Optimization + Simulation — the money shot (2.5 min) · `/optimization`

This is the core of the pitch: *optimize, then prove it's better.*

1. **Configure a run:** horizon **weekly**, section scope **all**, lock-first **48h**
   (protects near-term committed possessions). "Lock-first means the optimizer won't
   move anything already promised in the next two days."
2. **Run optimization.** It enqueues a job; the status polls
   queued → running → done. When it lands, walk the **KPI cards** (blocks used,
   utilization, maintenance scheduled) and the **plan berth-board** — point out a
   **bundle** (compatible co-located work sharing one possession) and a **locked**
   window. *"CP-SAT gave us a conflict-free plan that bundles compatible work and
   stays out of the peak."*
3. **Run simulation.** "A plan looks good on paper — does it hold up against real
   traffic? We run the plan **and** a naive first-come baseline through the **same**
   SimPy discrete-event model and compare."
4. **Read the comparison panel.** The bar chart + KPI deltas: **total delay down**
   (typically a large reduction), **fewer possessions**, **higher utilization**,
   **more criticality retired**, **fewer forced diversions**. Land the line:

   > *"Same trains, same corridor. The optimized plan cuts modelled train-delay by
   > roughly [read the % off the panel], using fewer blocks. That delta is produced
   > live by the simulation — it is not a slide."*

**If the optimizer stub returns thin metrics,** lean on the simulation panel — it is
self-contained and always produces a real baseline-vs-optimized delta. You can even
show it standalone:

```bash
python -m simulation.corridor_sim        # prints the full comparison JSON
```

---

## 5 · Approvals & Audit — governance (2 min) · `/approvals`

Log out, sign back in as the **approver** (or switch accounts). Point out what is now
greyed out: the approver's optimizer and "New request" buttons are disabled, with a
banner saying why. *"Separation of duties — the role that signs a plan off can't be the
role that built it. The API enforces it too, not just the UI."*

1. **Load the run** by id. Show the run's **output hash** on screen.
2. Press **Approve** → the **MFA dialog** appears. "Only the approve action — the one
   that commits a plan — is MFA-gated." Enter the TOTP code.
3. On success: the decision is **signed, hash-bound, and appended to the audit log.**
4. **The integrity demo (do this one — it lands well):** in a second browser context
   signed in as the **planner** (the approver can no longer run the solver), re-run the
   optimizer so the plan changes, then come back and try to approve the stale one. The
   backend returns **409** and the UI **forces a reload** — *"you can never approve a
   plan you didn't actually see."*
5. **Audit log** panel → **Verify**. It calls the live `GET /audit/verify` and
   confirms the **SHA-256 hash chain is intact**. "Every action is tamper-evident —
   change one row and verification fails."

---

## 6 · Close (30 sec)

"To recap: one unified, transparently-ranked backlog; an optimized, conflict-free,
peak-aware plan; a simulation that *proves* the plan beats business-as-usual; and an
MFA-gated, tamper-evident approval trail. A human always decides — the system never
controls signalling, and everything you saw ran on synthetic data. That's the
Unified Block Planning System."

---

## Q&A — likely questions and crisp answers

- **"Is this controlling the railway?"** No. Decision-support only. It proposes;
  a qualified human approves; it never actuates signalling, interlocking, or routing.
- **"Where does the priority come from?"** A transparent criticality score (safety
  class, overdue urgency, traffic impact) computed on the backend — shown factor by
  factor in the task detail. Submitted priority is an input signal, not the ranking.
- **"How do you know the plan is actually better?"** The simulation runs the
  optimized plan and a naive baseline through the *same* discrete-event traffic
  model; the deltas you saw are measured, not assumed.
- **"What stops someone approving a tampered plan?"** The approval is bound to the
  plan's output hash (stale plans 409) and every decision is written to a SHA-256
  hash-chained audit log you can verify on the spot.
- **"Which parts are still mocked?"** Three read-only views (traffic
  recommendations, the audit *log list*, and the per-task plan schedule) render from
  a clearly-labelled adapter; each flips to a live endpoint with a one-line change
  once the backend exposes it. The optimize, simulate, approve, and verify paths are
  all live.

---

## Roles for a 3-person live demo

- **Driver (Member 3):** runs the console, follows this script.
- **Backend (Member 1):** watches logs, ready to reseed/restart, answers data/audit Qs.
- **Optimizer (Member 2):** narrates the CP-SAT/bundling/traffic decisions, answers
  algorithm Qs.

