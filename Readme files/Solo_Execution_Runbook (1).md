# Solo Execution Runbook
## Step-by-Step Build Guide for One Developer

> This is the same 8 phases as `Execution_Runbook.md`, restructured for a single person doing everything. No parallel tracks, no owners, no branch-protection-against-teammates — just one continuous, strictly ordered path. Where the team version says "Member X, paired with Member Y," this version just says "you, in this order." Don't start a phase until the previous phase's Definition of Done is actually true — with no teammate to catch a shortcut, that discipline is entirely on you now.

---

## The Work Plan — 13 Working Days, Full Scope, Nothing Cut

Six people working the phases in parallel is not the same job as one person doing them in sequence — you can't just divide the team timeline by six. This plan keeps every component from the Master Implementation Plan intact — the ML correction layer, full PostGIS geometry, the Redis-backed async job queue, MFA on approvals — and instead of trimming scope, it gives the work enough real days to get done properly. Assume ~6–7 focused hours per working day; treat "morning"/"afternoon" as roughly-even halves of that, not literal clock times.

| Day | Phase / sub-steps | What you're doing | Checkpoint at end of day |
|---|---|---|---|
| **1** | Phase 1 (all) | Read the Plan + PRD fully; repo + folder structure; install Python/Node/Docker tooling; `docker-compose.yml` (db, redis, backend, frontend); `.env` + `.env.example`; conventions; start the Decisions & Assumptions note | `docker-compose up` runs cleanly; `.env.example` committed |
| **2** | Phase 2, steps 1–3 | Full SQLAlchemy schema (all 15 tables); Alembic migration; synthetic data generator (sections/tracks/blocks incl. one single-line + one double-line; 20–30 tasks across TMS/SMMS/TDMS; 5–10 trains); hand-seed the compatibility matrix | All tables exist and are populated with data you've actually inspected, not just generated |
| **3** | Phase 2, steps 4–5 → Phase 3, steps 1–3 | CRUD endpoints tested via `/docs`; define and implement the criticality scoring formula; persist score + breakdown on create/update | `/docs` endpoints return sensible values; a sample task shows a correct, explainable score |
| **4** | Phase 3, steps 4–6 (incl. the ML layer — not optional in this plan) | `GET /maintenance/ranked`; unit tests for correct ordering; implement the XGBoost correction layer as a required, additive, capped adjustment on top of the base score | Ranked endpoint + tests pass; correction layer demonstrably doesn't override the explainable base score |
| **5** | Phase 4 (all) | Review the compatibility matrix; build the bundling detector; write both the "should bundle" and "should NOT bundle" tests | Both test cases pass |
| **6** | Phase 5 (all) | `get_affected_trains`; `evaluate_alternate_capacity` against real PostGIS geometry; `recommend_traffic_response`; test both the double-line (reroute) and single-line (reschedule) branches | Both branches implemented and tested against real spatial queries |
| **7** | Phase 6, steps 1–2 | OR-Tools CP-SAT model: decision variables, all hard constraints, the 3-term weighted objective, commented weight constants; weekly + monthly run modes off one core builder function | Both run modes build a valid model on your synthetic dataset |
| **8** | Phase 6, steps 3–7 | Warm-started incremental re-optimization; solver time limit; wire into FastAPI via a proper **Redis-backed job queue (RQ or Celery)** — the full async setup, not the lighter in-process shortcut; store hashed results; full constraint tests | No overlaps; every safety-flagged task scheduled; at least one bundle actually used; incremental re-solve measurably faster than a full solve |
| **9** | Phase 7A (all) | SimPy corridor model; baseline vs. optimized configs; metrics collection; `POST /simulation/run`; confirm optimized beats baseline on your data | Simulation runs live and produces a believable, favorable comparison |
| **10** | Phase 7B, steps 6–8 | React project + all 5 page shells/routing; `MaintenancePlanner.tsx` (ranked table + explainability breakdown); `NetworkOverview.tsx` (`react-leaflet`, real geometry) | Two of five pages fully working against live data |
| **11** | Phase 7B, steps 9–11 | `TrafficView.tsx`; `OptimizationResults.tsx` (`recharts`, live data only); `ApprovalView.tsx` (Approve/Modify/Reject); consistent Tailwind/shadcn styling; remove every last piece of mocked JSON | All 5 pages working end-to-end against the live backend |
| **12** | Phase 8A + 8B | Full JWT auth incl. **MFA/step-up on the approval endpoint**; Pydantic bounds everywhere; audit log helper wired into every state-changing endpoint; Redis + Postgres lockdown (AUTH, least-privilege roles); rate limiting; secrets hygiene check; constraint-safety test; first full end-to-end run | Security checklist complete; one clean end-to-end pass recorded |
| **13** | Buffer + Phase 8C | Fixed-day buffer for whatever overran (there's always something) *first*; second end-to-end run with fresh eyes; write the demo script + slides; rehearse at least 3 times, recorded if you're alone | Everything on the Master Checklist below is checked; demo rehearsed and timed |

**If a day runs long, the fix is to extend the plan by a day, not to cut a component out of it.** Day 13 is deliberately positioned as slack — if Days 1–12 stayed on track, you get a genuinely relaxed final day of testing and rehearsal instead of a scramble.

---

## Solo Developer Practices (do these throughout, not just once)

- **Commit after every completed sub-step, not just every phase.** With no teammate's work to protect, small frequent commits are entirely for *your* safety — the ability to roll back to the last known-good state when something breaks at 2am.
- **Use the Master Checklist at the bottom of this document as a running journal**, checked off in real time. There's no teammate to remind you what's actually done versus what you think is done.
- **Time-box each day and set a hard "move on" rule.** The single biggest solo risk is sinking a disproportionate amount of time into one part you find interesting (tuning OR-Tools weights is a classic time sink) while the rest of the system doesn't exist yet. If a day runs long, note exactly what's left, move on, and pick it back up first thing the next morning or during the Day 13 buffer — don't drop it.
- **Re-read your own code the next day before calling a phase done.** You don't have a reviewer, so this is your substitute: a fresh-eyes pass, even just 10 minutes, catches things same-day-you misses.
- **Write the test before you're fully confident you're right**, not after. On a team, a reviewer sometimes catches a wrong assumption; solo, an automated test is the only thing that will.
- **Protect a demo-rehearsal slot at the end no matter what got cut earlier.** A working, well-rehearsed smaller system beats a bigger, untested one every time.

---

## Git Workflow for a Solo Build

You don't need branch protection or pull-request review — there's no one to conflict with. But version control is still your safety net, so:

1. Work in a simple branch per phase (e.g., `phase-2-data-layer`), even though you're the only one touching it — this keeps `main` always in a known-good state.
2. Merge into `main` yourself once a phase's Definition of Done is met, and tag it (`git tag v0.1-phase2-done`) — these tags become checkpoints you can return to or demo from if a later phase goes wrong.
3. Commit small and often within a phase — after each numbered sub-step is a reasonable rhythm.

---

## Phase 1 — Set Up Your Tools

### Steps
1. **Read the Master Implementation Plan and PRD once, start to finish, before writing any code.** Since there's no kickoff meeting to force this, it's easy to skip — don't. You need the whole shape of the system in your head before you start, or later phases will feel disconnected from earlier ones.
2. **Create the repo** with this folder structure:
   ```
   /backend        (FastAPI, Python)
   /frontend       (React, TypeScript)
   /optimization   (OR-Tools models, bundling, traffic engine — Python)
   /simulation     (SimPy scripts)
   /data           (synthetic data generation scripts, seed files)
   /docs           (this runbook + the plan + the PRD)
   /infra          (Docker, docker-compose.yml, .env.example)
   ```
3. **Install tooling:**
   - Backend: Python 3.11+. Create a virtual environment (`python -m venv venv`), activate it, then:
     ```
     pip install fastapi uvicorn sqlalchemy psycopg2-binary geoalchemy2 ortools simpy scikit-learn xgboost pydantic python-jose[cryptography] passlib[bcrypt] python-multipart alembic
     ```
   - Frontend: Node.js 18+. Scaffold with Vite (`npm create vite@latest frontend -- --template react-ts`), install Tailwind CSS, shadcn/ui, `react-leaflet`, and `recharts`.
   - Database: PostgreSQL 15+ with the PostGIS extension, easiest run via Docker for a consistent environment.
   - Docker: install Docker Desktop, create `infra/docker-compose.yml` with services: `db` (postgres+postgis), `redis`, `backend`, `frontend`.
4. **Create `.env.example`** (committed) and `.env` (gitignored immediately) with: `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, `JWT_ALGORITHM=HS256`, `ACCESS_TOKEN_EXPIRE_MINUTES=15`.
5. **Pick your own conventions and stick to them:** Python formatting (black + flake8), TypeScript formatting (ESLint + Prettier), a commit-message style — consistency matters even solo, because you'll be reading your own code under time pressure later.
6. **Start a "Decisions & Assumptions" note** (a section in your PRD, or a plain file) — every judgment call you make (a criticality weight, a compatibility rule) gets written down here the moment you make it. You will not remember your own reasoning three phases from now otherwise.

### Common Mistakes to Avoid
- Skipping straight to code without reading the full plan first — solo, there's no teammate whose questions force you to notice the gaps in your own understanding.
- Forgetting to enable the PostGIS extension before creating geometry columns.
- Committing a real `.env` with secrets in it, even once.

### Definition of Done
Repo exists with the folder structure above; `docker-compose up` brings up an empty Postgres + Redis without errors; `.env.example` exists and `.env` is gitignored.

---

## Phase 2 — Build Your Data Foundation

### Steps
1. **Create the schema** in `backend/models.py` as SQLAlchemy models — exactly these tables and fields:
   - `railway_sections`: section_id (PK), name, geometry
   - `tracks`: track_id (PK), section_id (FK), line_number, status
   - `blocks`: block_id (PK), track_id (FK), start_time, end_time, availability_status
   - `signal_assets`: signal_id (PK), block_id (FK), status
   - `traction_assets`: asset_id (PK), block_id (FK), status
   - `maintenance_tasks`: task_id (PK), **source_system** (enum: TMS/SMMS/TDMS), asset_type, section_id (FK), block_id (FK, nullable), submitted_priority (int), computed_criticality_score (float, nullable), criticality_breakdown (JSON, nullable), estimated_duration (int, minutes), required_resources (JSON), preferred_window (JSON), dependencies (JSON), safety_constraints (JSON), compatibility_group (string), status
   - `trains`: train_id (PK), **train_category** (enum: passenger/goods), type, priority
   - `train_schedules`: schedule_id (PK), train_id (FK), route_id (FK), planned_departure, planned_arrival
   - `routes`: route_id (PK), **corridor_type** (enum: single-line/double-line)
   - `alternate_routes`: id (PK), route_id (FK), alternate_route_id (FK)
   - `resources`: resource_id (PK), type (enum: crew/equipment), availability (JSON)
   - `compatibility_matrix`: id (PK), task_type_a, task_type_b, compatible (bool), conditions (text)
   - `plans`: plan_id (PK), horizon_type (enum: weekly/monthly), generated_at, locked_until, status
   - `optimization_runs`: run_id (PK), input_snapshot_hash, solver_version, output_hash, metrics (JSON), created_at
   - `audit_log`: id (PK), actor_id, action, entity, before_state (JSON), after_state (JSON), timestamp, plan_version_hash
2. **Migrate:** `alembic init migrations`, `alembic revision --autogenerate -m "initial schema"`, `alembic upgrade head`. Check all tables exist (`\dt` in psql, or a GUI like DBeaver).
3. **Write the synthetic data generator** at `data/generate_synthetic_data.py`:
   - 2 railway sections — make one single-line and one double-line, so Phase 5's fallback logic has something real to be tested against.
   - 20–30 maintenance tasks spread across TMS/SMMS/TDMS (roughly a third each), overdue_days 0–60, ~10–20% safety-flagged, duration 30–240 minutes.
   - 5–10 trains, mixed passenger/goods, schedules across a simulated week.
   - **Seed `compatibility_matrix` by hand, not randomly** — it encodes a safety claim. A reasonable starting point: Track + Signal generally compatible if not on the same physical asset; Track + Traction compatible only with confirmed traction de-energization; Signal + Traction generally compatible. Log this as an assumption in your Decisions note.
4. **Build CRUD endpoints:** `GET /sections`, `GET /blocks`, `GET /maintenance`, `POST /maintenance`, `GET /trains`, `GET /routes`.
5. **Test it yourself:** `uvicorn main:app --reload`, open `http://localhost:8000/docs`, call each endpoint manually, confirm the data looks right. Since nobody else will query this data and notice something's off, actually look at the values, don't just check for a 200 response.

### Common Mistakes to Avoid
- Missing foreign keys — leads to orphaned records that silently break joins two phases from now.
- Randomizing the compatibility matrix instead of hand-crafting it.
- Inconsistent `source_system` tagging — breaks the named-mapping story later.

### Definition of Done
Every table exists and is populated with realistic data; `/docs` shows all endpoints working and returning sensible values on manual inspection.

---

## Phase 3 — Score Maintenance Jobs by Urgency

### Steps
1. **Define the formula:**
   ```
   computed_criticality_score =
       0.5 × safety_criticality_class   (0–100 scale)
     + 0.3 × urgency_factor             (0–100 scale, from overdue_days)
     + 0.2 × availability_impact_factor (0–100 scale, from block's traffic importance)
   ```
   - `safety_criticality_class`: safety-flagged = 100, high = 75, medium = 50, low = 25.
   - `urgency_factor`: `min(overdue_days / 60 * 100, 100)`.
   - `availability_impact_factor`: normalize by trains passing through that block per day.
2. **Implement** as a pure function in `backend/services/criticality_scoring.py` returning `(score, breakdown_dict)`.
3. **Persist** both `computed_criticality_score` and `criticality_breakdown` back onto the task row on create/update.
4. **Build `GET /maintenance/ranked`**, sorted by score descending, breakdown included.
5. **Add the learned correction layer** with XGBoost: a small additive adjustment (capped at ±10 points) layered on top of the base scorecard, trained on a simulated "historical outcome" dataset you construct yourself. Keep it additive and capped so the transparent base score still dominates the final ranking.
6. **Write unit tests** with hand-crafted examples where you already know the correct ordering (e.g., a safety-flagged 45-day-overdue task must outrank a non-safety 5-day-overdue one). Since there's no reviewer to catch a wrong assumption, this test is your only check.

### Common Mistakes to Avoid
- Letting the score depend on `submitted_priority` — defeats the point.
- Mixing un-normalized values in the weighted sum.
- Forgetting to persist the breakdown — Phase 7's explainability screen needs it.

### Definition of Done
Every task has a computed score and stored breakdown; `GET /maintenance/ranked` returns a sensible order; unit tests pass; you can explain, in one sentence, why any given task got its score.

---

## Phase 4 — Find Jobs You Can Bundle Together

### Steps
1. **Review your own `compatibility_matrix`** from Phase 2 with fresh eyes before building on it.
2. **Write the bundling detector** at `optimization/bundling.py`: for tasks near the same block/section with overlapping `preferred_window`, check each pair against `compatibility_matrix`, group compatible ones into candidate bundles.
3. **Output format:** `{bundle_id, block_id, task_ids: [...], combined_duration}` — `max()` for parallel-compatible pairs, `sum()` for sequential ones, per the matrix's `conditions`.
4. **Test both directions:** one set of 3 tasks that should bundle, one set of 3 that shouldn't. Write both tests — it's tempting to only write the one that confirms your logic works.
5. **Decide the pipeline order:** bundling candidates get pre-computed and passed into OR-Tools (Phase 6) as *candidates*; the solver makes the final call jointly with scheduling.

### Common Mistakes to Avoid
- Treating "same section" as good enough without checking the actual matrix.
- Only testing the "should bundle" case.

### Definition of Done
A demonstrable, unit-tested "should bundle" case and a demonstrable, unit-tested "should NOT bundle" case.

---

## Phase 5 — Factor In Train Traffic

### Steps
1. **Write `get_affected_trains(block_id, time_window)`** in `optimization/traffic_engine.py` — query `train_schedules` joined with `routes` for overlapping trains.
2. **Write `evaluate_alternate_capacity(route_id, time_window)`:** check `corridor_type`. Double-line → check `alternate_routes` for a free window. Single-line → return `no_alternate_available`, don't fabricate one.
3. **Write `recommend_traffic_response(block, affected_trains)`:** alternate exists and is free → recommend reroute; otherwise → recommend a shifted time window within the task's `preferred_window`.
4. **Return** `{block_id, affected_train_ids, recommendation_type: "reroute"|"reschedule", details}`.
5. **Test both branches explicitly:** one double-line block with a genuinely free alternate; one single-line block.

### Common Mistakes to Avoid
- Assuming every corridor has an alternate line — the single-line branch needs to actually run, not just exist as a comment.
- Recommending an alternate without checking it's actually free.

### Definition of Done
Both branches implemented and each has a passing test.

---

## Phase 6 — Build the Scheduling Engine

### Steps
1. **Set up OR-Tools CP-SAT** at `optimization/scheduler.py`. Write these decisions down in comments as you make them — you're the only one who'll remember otherwise:
   - **Decision variables:** an interval per task (start, duration, end); a boolean per candidate bundle.
   - **Hard constraints:** `AddNoOverlap` per shared block/track; safety/severely-overdue tasks must land within the horizon (deadline constraint); bundled tasks share one interval when used; resources can't be double-booked.
   - **Objective (weighted sum, in priority order):** Term 1 (highest weight) minimize unresolved safety/overdue backlog; Term 2 minimize total estimated train delay (from Phase 5); Term 3 (lowest weight) maximize bundling, minimize block count, maximize alternate-line usage.
   - Put weight constants at the top of the file with a one-line comment each.
2. **Implement two run modes:** `solve_weekly(tasks, horizon_days=7, lock_first_hours=48)` and `solve_monthly(tasks, horizon_days=30)`, both calling the same core builder function.
3. **Implement incremental re-optimization:** `resolve_incremental(existing_plan, new_event)` using `model.AddHint(...)` from the previous solution.
4. **Set a solver time limit** (e.g., `solver.parameters.max_time_in_seconds = 30`) — non-negotiable, this is what stops a live demo from hanging.
5. **Wire into the API asynchronously via a real Redis-backed job queue (RQ or Celery):** `POST /optimization/run` enqueues the solve and returns a `run_id` immediately; a worker process picks it up from Redis; `GET /optimization/{run_id}` polls for status/result. This is the full setup from the Master Implementation Plan, not the lighter in-process shortcut.
6. **Store results** in `optimization_runs` with `input_snapshot_hash` and `output_hash`.
7. **Test on your Phase 2 dataset:** no overlaps on any block; every safety-flagged task scheduled; at least one Phase 4 bundle actually used.

### Common Mistakes to Avoid
- No solver time limit.
- A "hard" constraint accidentally added as a soft objective term — write a test that actively tries to break each hard constraint.
- Uncommented weight constants you won't remember the reasoning for later.

### Definition of Done
Both weekly and monthly solves complete within the time limit; every hard constraint has a passing automated test; incremental re-solve is demonstrably faster than a full solve.

---

## Phase 7 — Prove It Works, Then Build the Dashboard

Do these as two clearly separate sub-phases, in this order — simulation first, so the dashboard has real numbers to display from day one instead of guessing at a shape.

### 7A — Simulation (do this first)
1. **Build the SimPy model** at `simulation/corridor_sim.py`: corridor as a SimPy `Environment`, tracks as `Resource` objects, trains as processes that get delayed if a track is occupied.
2. **Build two configs:** `run_baseline(tasks)` (independent, uncoordinated, first-come scheduling) and `run_optimized(plan)` (using Phase 6's output).
3. **Collect metrics:** total simulated delay, blocks used, tasks completed, block utilization %, alternate-line utilization %.
4. **Build `POST /simulation/run`:** takes a `plan_id`, runs both, returns the comparison.
5. **Test it:** confirm optimized beats baseline on your synthetic scenario. If it doesn't, go back and adjust Phase 6's weights — don't adjust the simulation until the numbers look right.

### 7B — Dashboard (do this second, once real data exists to point it at)
6. **Set up pages** in `frontend/src/pages/`: `NetworkOverview.tsx`, `MaintenancePlanner.tsx`, `TrafficView.tsx`, `OptimizationResults.tsx`, `ApprovalView.tsx`.
7. **`MaintenancePlanner.tsx`:** ranked task table from `GET /maintenance/ranked`, expandable rows showing `criticality_breakdown`. Not optional.
8. **`NetworkOverview.tsx`:** `react-leaflet` view of the corridor — a simplified schematic is fine.
9. **`OptimizationResults.tsx`:** call `POST /simulation/run`, render with `recharts`. Numbers must come from the live response, never typed into the component.
10. **`ApprovalView.tsx`:** Approve / Modify / Reject, calling `POST /recommendations/{id}/approve` (which Phase 8 wires to the audit log).
11. **Style consistently** with Tailwind + shadcn/ui across all five pages.

### Common Mistakes to Avoid
- Building the dashboard against mocked JSON and only connecting the real backend at the end — connect early, even with ugly data, so integration bugs surface with time left to fix them.
- Leaving example numbers hardcoded in JSX "just for now."
- Trying to do simulation and dashboard "at the same time" by context-switching every hour — solo, that's slower than finishing one, then the other. Resist the urge.

### Definition of Done
All five pages work against live backend data; changing the synthetic data changes the displayed numbers.

---

## Phase 8 — Lock It Down, Test It, Get Demo-Ready

Three sub-phases, in this order: security, then testing, then demo prep.

### 8A — Security
1. **Implement JWT auth:** 15-minute access token with `role`/`department` claims, refresh token in an httpOnly cookie.
2. **Guard state-changing endpoints** with a role dependency, especially `POST /recommendations/{id}/approve`.
3. **Add MFA/step-up verification specifically on the approval endpoint** (a second factor — TOTP is enough for a prototype) — approving a block plan is the one action in this system that deserves stronger-than-default auth, even in an MVP.
4. **Add explicit Pydantic bounds** on every input field (e.g., `estimated_duration: int = Field(gt=0, le=1440)`).
5. **Implement the audit log write** via one reusable `log_action(actor, action, entity, before, after)` helper, called from every state-changing endpoint.
6. **Lock down infra:** Redis with `requirepass`, internal network only; Postgres with a scoped `app_user` role, never superuser.
7. **Add basic rate limiting** on `POST /optimization/run` and `POST /simulation/run`.
8. **Check secrets hygiene:** `.env` gitignored, nothing leaked into git history.

### 8B — Testing
9. **Write a constraint-safety test:** try to force overlapping tasks onto the same block, assert the solver refuses.
10. **Run the full end-to-end flow yourself, twice, on two different days if possible** — fresh eyes the second time catch things the first pass missed. Submit a task → see its score → see bundling → run optimization → see the simulation comparison → approve a plan → confirm the audit log.

### 8C — Demo Prep
11. **Write a 3–4 minute demo script** covering Phases 2→7 live. Rehearse it at least 3 times — out loud, timed, on your own since there's no team to rehearse in front of. Recording yourself and watching it back is a reasonable substitute for a live audience.
12. **Prepare a short slide deck:** problem → architecture (reuse the diagram from the Master Implementation Plan) → what makes it different (bundling + traffic-awareness) → live demo → simulation impact numbers → roadmap (this is where the Phase-3+ vision, like the earlier Digital-Twin idea, belongs).
13. **Prepare answers to the likely questions:**
    - *"Is this trained on real Indian Railways data?"* → No — clearly labeled synthetic data, explain why and what it's calibrated against.
    - *"What stops this from being three separate schedulers?"* → Show the shared resource pool and the bundling proof case live.
    - *"How do you know your compatibility rules are safe?"* → Mentor-informed assumptions flagged for validation, not asserted facts.
    - *"You're solo — how did you validate this without a team reviewing it?"* → Point to your automated constraint-safety tests and the two-pass end-to-end runs as your substitute for peer review.

### Common Mistakes to Avoid
- Skipping rehearsal because "I already know what I'm going to say" — saying it out loud under time pressure is a different skill than knowing it.
- A test account with a trivial password left active in the demo build.
- Not having an answer ready for "is this real data" or "you built this alone?" — both will come up.

### Definition of Done
Security checklist complete; full flow run successfully twice; demo rehearsed at least 3 times within the time limit; answers to the four questions above are ready.

---

## Master Checklist (tick through this once, at the very end)

- [ ] Repo, folder structure, and tooling set up
- [ ] All 15 tables created and populated with realistic (hand-crafted where it matters) synthetic data
- [ ] Every task has a computed, explainable criticality score — not a self-reported one
- [ ] At least one demonstrated "should bundle" and one "should NOT bundle" test case
- [ ] Both the double-line (reroute) and single-line (reschedule) traffic paths work and are tested
- [ ] Weekly and monthly plans both generate successfully within the solver time limit
- [ ] Every hard constraint has a passing automated test proving it can't be violated
- [ ] Incremental re-optimization is demonstrably faster than a full rebuild
- [ ] Baseline-vs-optimized simulation runs live and drives every number on the dashboard
- [ ] All five dashboard pages work against live backend data, not mocked JSON
- [ ] Auth, RBAC, audit logging, and infra lockdown (Redis/Postgres) are all in place
- [ ] Full end-to-end flow tested at least twice, on two different days if possible
- [ ] Demo rehearsed at least 3 times, timed, with answers ready for the four likely questions
