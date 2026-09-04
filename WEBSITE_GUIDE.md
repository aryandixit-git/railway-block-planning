# Unified Block Planning System — Full Guide (in simple words)

> **SIH26027 — AI-Powered Unified Block Planning to Maximize Asset Availability**
> A decision-support tool for Indian Railways maintenance planning.

---

## 1. What is this system, in one paragraph?

Railways need to take small stretches of track "off traffic" for a while so crews can
do maintenance (fixing tracks, signals, or overhead electric lines). That off-traffic
time window is called a **block**. If you give too many blocks, trains get delayed. If
you give too few, maintenance piles up and safety drops. This website helps a human
planner decide **which maintenance jobs to do, on which track, at what time**, so that
the most important work gets done while trains keep moving. It gathers maintenance
requests from three railway systems, scores how urgent each one is, suggests how to
handle train traffic around the work, runs a math optimizer to build a conflict-free
schedule, simulates how good that schedule is, and finally lets an authorized officer
approve it — with a tamper-proof record of every decision.

---

## 2. The three golden rules (read this first)

The system shows this banner on every screen, and it means exactly what it says:

1. **Decision-support only.** It gives *advice*. A human always makes the final call.
2. **It never touches real train control.** It does NOT control signals, interlocking,
   or train routing. It cannot move a train or change a signal. It only produces a plan
   on screen.
3. **All data is synthetic.** Everything you see is realistic but fictional demo data —
   not live Indian Railways data.

---

## 3. Who uses it — the five roles

When you log in, the system knows your **role**. Your role decides what buttons you can
actually use. Everyone can *look* at almost everything (it is a shared operating
picture), but only certain roles can *change* things. This is called RBAC
(role-based access control).

Writing is split deliberately: the roles that **build** a plan cannot approve it, and the
approver cannot build one. That is **separation of duties** — the reason an approval is
worth anything is that it comes from someone who did not produce the thing being approved.

| Role | Who they are | What they can do |
|------|--------------|------------------|
| **Engineer** | Field/maintenance engineer | Raise new maintenance requests; view everything. |
| **Planner** | Maintenance planner | Raise requests; **run the optimizer**; run simulations; view everything. |
| **Controller** | Traffic/section controller | Raise requests; run the optimizer; run simulations; view traffic advice; view everything. |
| **Approver** | Senior authorizing officer | **Approvals only** — the one role that can Approve / Reject / send back a plan, and only after passing an extra security check (MFA). Reads plans and the audit trail, but **cannot** raise requests or run the optimizer. |
| **Auditor** | Compliance / safety auditor | Read-only. Views plans and the full audit trail, and verifies it has not been tampered with. |

**Demo logins** (fictional, for testing only — not real credentials):
`planner1`, `engineer1`, `controller1`, `approver1`, `auditor1` — all with password
`Demo@12345`. The `approver1` account also has an MFA authenticator code, because
approving a plan needs that second step. Sign in as `planner1` to build a plan, then
switch to `approver1` to sign it off — on `approver1` the optimizer and "New request"
buttons are disabled on purpose, and the API refuses those calls too.

---

## 4. The five pages (screens) and what each one does

After login you land on the **Maintenance Planner**. A left navigation lets you move
between five pages.

### Page 1 — Maintenance Planner (`/planner`)
This is the "inbox" of maintenance work.

- **Top metric cards:** how many requests are open, how many are safety-flagged, how
  many are overdue, and the average urgency score.
- **Ranked backlog table:** every maintenance task, sorted from most urgent to least.
  The urgency ("criticality") is computed by the system itself, **not** by whoever
  submitted the request — so nobody can jump the queue just by marking their own job
  "priority 1".
- **Click a task** to open its details and see *why* it got that score (the breakdown:
  is it safety-flagged? how overdue is it? how busy is that stretch of track?).
- **"New request" button:** raise a new maintenance job. You pick which system it came
  from (TMS = track, SMMS = signals, TDMS = traction/electric), the asset type, the
  section, the block, a suggested priority, how long it will take, and how overdue it
  is. The system scores it the moment you save it.

### Page 2 — Network Overview (`/network`)
This is the "map and track picture."

- **Metric cards:** number of sections, blocks, routes (split into double-line vs
  single-line), and trains (passenger vs goods).
- **Berth board (occupancy timeline):** one lane per track showing time windows in
  colour — green = available, amber = reserved, red = blocked. This is the schematic
  picture of when each track is free.
- **Sections and Routes lists:** names of the modelled sections, and how many routes
  are double-line vs single-line. This matters because it changes how traffic is
  handled (see next page).
- **Geographic map:** an optional real-map view (OpenStreetMap) showing where each
  section actually is, drawn from its stored geographic shape.

### Page 3 — Traffic View (`/traffic`)
This answers: "If we block this track for maintenance, what happens to the trains?"

For each maintenance block, the system gives **one of three recommendations**:

- **Reroute** — only possible on a **double-line** section. If the parallel track is
  free during the work window, send the affected trains onto the other line. The card
  shows which trains are affected and the route change (e.g. Route 1 → Route 2).
- **Reschedule** — move the work (or the trains) to a suggested free window. Used when
  there is no free alternate track, or on **single-line** sections where there is no
  other line to divert to.
- **Proceed** — no trains are affected in that window, so the work can just go ahead.

A **Refresh** button re-asks the backend for the latest advice.

### Page 4 — Optimization Results (`/optimization`)
This is the "let the computer build the best schedule" page.

- A planner or controller starts an optimization **run**. The heavy math (an
  OR-Tools CP-SAT solver) runs in the background so the website never freezes.
- When it finishes, the page shows the resulting schedule and **before-vs-after
  numbers**: the baseline (do-nothing) metrics next to the optimized metrics, so you
  can see how much better the plan is. Every number on screen comes straight from the
  backend result — nothing is faked.
- Approvers and auditors can read every run on this page, but the run buttons are
  disabled for them — building a plan is not their job.

### Page 5 — Approvals (`/approvals`)
This is where a plan becomes official — and where it is audited.

- Load a run by its ID to see its status, planning horizon, and a security fingerprint
  (a hash) of the exact plan.
- **Approver only:** three actions — **Approve**, **Request modification** (send it back
  with a note), or **Reject** (with a reason).
- **Approving needs MFA:** the approver must enter a fresh code from their authenticator
  app. No code, no approval.
- **Tamper protection:** approval is locked to the exact plan fingerprint the approver
  reviewed. If the plan changed underneath them, the approval is refused (you cannot
  approve one thing and have a different thing slip through).
- **Audit panel:** shows the full history of who did what, newest first, and a
  **Verify** button that checks the whole record is an unbroken, untampered chain.
- Non-approvers see the page but with a banner saying their view is advisory only.

---

## 5. How it all works end-to-end (the full workflow)

Think of it as an assembly line. Work flows left to right:

1. **Collect** — Maintenance requests arrive from three source systems (TMS for track,
   SMMS for signals, TDMS for traction). Engineers and planners can also raise new ones
   by hand on the Planner page.

2. **Score** — The moment a request is saved, the system computes a **criticality
   score**. Safety-flagged jobs and badly-overdue jobs on busy stretches rank highest.
   This score — not the submitter's own opinion — sets the queue order.

3. **See the network** — On Network Overview the planner checks which tracks are free
   and when, and which sections are single- vs double-line.

4. **Handle traffic** — On Traffic View the system says, block by block, whether to
   reroute trains (double-line only, if the other track is free), reschedule, or just
   proceed.

5. **Optimize** — The planner runs the optimizer. It packs the most valuable
   maintenance into the available blocks **without creating conflicts** (no two clashing
   jobs on the same asset, respecting how long each takes, which crews/equipment are
   free, and the compatibility rules between job types). It runs in the background and
   the result is stored.

6. **Simulate** — The plan is run through a simulation to compare the optimized outcome
   against the do-nothing baseline, so the improvement is measurable, not just claimed.

7. **Approve** — A senior approver — someone other than the planner who built it, and a
   role deliberately barred from running the optimizer — reviews the plan, passes the MFA
   check, and approves, rejects, or sends it back. The approval is bound to the exact plan
   they saw.

8. **Audit** — Every step — create, run, approve, reject, modify — is written to an
   **append-only, hash-chained audit log**. Each entry is linked to the one before it by
   a cryptographic fingerprint, so if anyone edits or deletes history, the chain breaks
   and the Verify check catches it.

---

## 6. Why the design choices matter (the safety story)

- **The score is computed by the system, not the submitter** → nobody games the queue.
- **Only approvers can approve, and only with MFA** → a single stolen password is not
  enough to authorize maintenance.
- **The approver cannot build the plan it approves** → separation of duties. The role that
  signs off cannot raise requests or run the optimizer, so no one countersigns their own
  work. Enforced at the API, not just hidden in the UI.
- **Approval is tied to a plan fingerprint** → you cannot review one plan and have a
  swapped-in different plan get approved.
- **The audit log is hash-chained and append-only** → the record of decisions is
  tamper-evident; auditors can prove it was not altered.
- **The system never controls signals or trains** → even a total software failure cannot
  cause an unsafe railway movement. It only ever produces advice on a screen.
- **Everything is synthetic** → safe to demo publicly with zero risk to real operations.

---

## 7. Quick glossary

- **Block** — a time window when a track (or part of it) is taken off traffic for work.
- **Section** — a stretch of railway line. Can be **single-line** (one track, trains
  share it) or **double-line** (two tracks, so trains can be diverted).
- **Criticality score** — the system's own measure of how urgent a maintenance job is.
- **Reroute / Reschedule / Proceed** — the three ways the system suggests handling
  trains around a maintenance block.
- **Optimizer (CP-SAT)** — the math engine that builds the best conflict-free schedule.
- **Simulation** — a dry-run that measures how good the plan is versus doing nothing.
- **MFA** — multi-factor authentication; the extra one-time code an approver must enter.
- **Audit log / hash chain** — the tamper-evident history of every action taken.
- **RBAC** — role-based access control; what each role is allowed to do.
- **Separation of duties** — the rule that whoever builds a plan cannot be the one who
  approves it; here, the approver is barred from raising requests and running the optimizer.
- **TMS / SMMS / TDMS** — the three source systems for track, signal, and traction
  maintenance requests.

