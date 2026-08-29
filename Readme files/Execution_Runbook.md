# Execution Runbook
## Step-by-Step Build Guide for the Master Implementation Plan

> **How to use this document:** this is the "how, exactly" companion to `Master_Implementation_Plan.md` (the "what and why") and `PRD_SIH26027.md` (the "definition of done"). Follow the 8 phases in order. Each phase lists an **Owner**, **Sub-steps** (do these in order, don't skip), **Common Mistakes** (the things that actually derail teams), and a **Definition of Done** (don't move to the next phase until this is true).
>
> **Team assumption:** a standard 6-person SIH team. If your team is a different size, merge or split roles — the phase structure stays the same either way.

---

## Team Roles

| Role | Owns | Primary Phases |
|---|---|---|
| **Member 1 — Team Lead / Backend Lead** | Overall architecture, FastAPI skeleton, API wiring, integration between everyone's work | 1, 2, 6, 7, 8 |
| **Member 2 — Database & Data Engineer** | PostgreSQL/PostGIS schema, synthetic data generation, source-system tagging | 2 |
| **Member 3 — AI/ML Engineer** | Criticality Scoring Sub-Model, optional ML prediction | 3 |
| **Member 4 — Optimization Engineer** | Bundling logic, traffic engine, OR-Tools scheduling engine | 4, 5, 6 |
| **Member 5 — Frontend/Dashboard Engineer** | React dashboard, all UI screens | 7 |
| **Member 6 — Simulation, Security & DevOps** | SimPy simulation, auth/RBAC, audit logging, Docker, testing, demo coordination | 7, 8 |

Write actual names next to these roles before you start. Whoever ends up short-staffed on a phase should pull in whoever finished their own phase early — don't let one person become a bottleneck the rest of the team just waits on.

---

## Phase 1 — Set Up Your Team & Tools
**Owner: Member 1, whole team participates**

### Sub-steps
1. **Kickoff meeting (1–2 hours, do this first, no exceptions).** Read the Master Implementation Plan and PRD together as a team, out loud if needed. Confirm everyone agrees on: what the system does, what it explicitly does NOT do (no auto signaling/interlocking control), and who owns which phase from the table above. Agree on a communication channel (WhatsApp/Slack/Discord) and a daily 15-minute sync time.
2. **Create the GitHub repo** with this folder structure, and have every member clone it before writing any code:
   ```
   /backend        (FastAPI, Python)
   /frontend       (React, TypeScript)
   /optimization   (OR-Tools models, bundling, traffic engine — Python)
   /simulation     (SimPy scripts)
   /data           (synthetic data generation scripts, seed files)
   /docs           (this runbook + the plan + the PRD)
   /infra          (Docker, docker-compose.yml, .env.example)
   ```
3. **Turn on branch protection on `main`** (require at least one review before merge). This single setting prevents the most common hackathon disaster: two people overwriting each other's work on the last night.
4. **Install tooling:**
   - Backend: Python 3.11+. Create a virtual environment (`python -m venv venv`), activate it, then:
     ```
     pip install fastapi uvicorn sqlalchemy psycopg2-binary geoalchemy2 ortools simpy scikit-learn xgboost pydantic python-jose[cryptography] passlib[bcrypt] python-multipart alembic
     ```
   - Frontend: Node.js 18+. Scaffold with Vite (`npm create vite@latest frontend -- --template react-ts`), then install Tailwind CSS, shadcn/ui, `react-leaflet`, and `recharts`.
   - Database: PostgreSQL 15+ with the PostGIS extension. Easiest path for a hackathon: run it via Docker so every teammate has an identical environment.
   - Docker: install Docker Desktop. Create `infra/docker-compose.yml` with four services: `db` (postgres+postgis image), `redis`, `backend`, `frontend`.
5. **Create `.env.example`** (committed) and `.env` (never committed — add it to `.gitignore` immediately) with: `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, `JWT_ALGORITHM=HS256`, `ACCESS_TOKEN_EXPIRE_MINUTES=15`.
6. **Agree on conventions:** Python formatting (black + flake8), TypeScript formatting (ESLint + Prettier), and a commit-message style (`feat:`, `fix:`, `docs:`) so history stays readable when six people are committing at once.
7. **Create a shared "Decisions & Assumptions" note** (can just be a section in the PRD you already have) — every time someone makes a judgment call (like a criticality weight or a compatibility rule), it gets written down there so it isn't silently reinvented by someone else later.

### Common Mistakes to Avoid
- Skipping the kickoff meeting "to save time" — this is the single biggest cause of two people building overlapping or conflicting pieces.
- Forgetting to enable the PostGIS extension before creating geometry columns — causes confusing migration errors later that look unrelated to the real cause.
- Committing a real `.env` file with secrets in it, even once — it stays in git history forever unless you rewrite history, so just don't.

### Definition of Done
Repo exists with the folder structure above; all 6 members have cloned it and pushed at least one commit; `docker-compose up` brings up an empty Postgres + Redis without errors; `.env.example` exists and `.env` is gitignored; everyone agrees on their assigned phase.

---

## Phase 2 — Build Your Data Foundation
**Owner: Member 2, paired with Member 1 for API wiring**

### Sub-steps
1. **Translate the data model into real tables.** Create `backend/models.py` with SQLAlchemy models for exactly these tables and fields:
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
2. **Run your first migration:** `alembic init migrations`, then `alembic revision --autogenerate -m "initial schema"`, then `alembic upgrade head`. Confirm all tables appear in the database (check with a GUI tool like pgAdmin or DBeaver, or `\dt` in `psql`).
3. **Write the synthetic data generator** at `data/generate_synthetic_data.py`:
   - 2 railway sections, each with 2–3 tracks and several blocks (make at least one section single-line and one double-line, so Phase 5's fallback logic has something real to be tested against).
   - 20–30 maintenance tasks spread realistically across TMS/SMMS/TDMS (roughly a third each), with randomized but plausible values: overdue_days between 0–60, ~10–20% flagged safety-critical, estimated_duration between 30–240 minutes.
   - 5–10 trains, a mix of passenger and goods, with schedules spread across a simulated week.
   - **Seed the `compatibility_matrix` by hand, not randomly.** This table encodes a safety claim, so it needs actual thought, e.g.: Track + Signal work generally compatible if not on the same physical asset; Track + Traction compatible only if traction de-energization is confirmed; Signal + Traction generally compatible. Mark this table explicitly as "assumption — validate with mentor" in your docs.
4. **Build basic CRUD endpoints** in `backend/routers/`: `GET /sections`, `GET /blocks`, `GET /maintenance`, `POST /maintenance`, `GET /trains`, `GET /routes`, etc.
5. **Test it:** run `uvicorn main:app --reload`, open `http://localhost:8000/docs` (FastAPI's auto-generated interface), and manually call each GET endpoint to confirm data comes back correctly.

### Common Mistakes to Avoid
- Forgetting foreign keys between tables — leads to orphaned records that silently break later joins in the optimizer.
- Randomly generating the `compatibility_matrix` instead of hand-crafting it — this table is your safety story; getting caught having randomized it is a bad moment in front of judges.
- Inconsistent `source_system` tagging — if this drifts, the "named mapping to TMS/SMMS/TDMS" story falls apart later.

### Definition of Done
Every table exists and is populated with realistic data; `/docs` shows all endpoints working; a teammate who wasn't involved in this phase can query the API and understand every field without asking you what it means.

---

## Phase 3 — Score Maintenance Jobs by Urgency
**Owner: Member 3**

### Sub-steps
1. **Define the scoring formula explicitly** (starting weights — refine with mentor input if you get the chance):
   ```
   computed_criticality_score =
       0.5 × safety_criticality_class   (0–100 scale)
     + 0.3 × urgency_factor             (0–100 scale, from overdue_days)
     + 0.2 × availability_impact_factor (0–100 scale, from block's traffic importance)
   ```
   - `safety_criticality_class`: map `safety_constraints` → safety-flagged = 100, high = 75, medium = 50, low = 25.
   - `urgency_factor`: `min(overdue_days / 60 * 100, 100)`.
   - `availability_impact_factor`: normalize by how many trains pass through that block per day.
2. **Implement it** as a pure function in `backend/services/criticality_scoring.py` that takes a task and returns `(score, breakdown_dict)` — the breakdown dict is what powers the explainability UI in Phase 7, so don't skip storing it.
3. **Persist both values** (`computed_criticality_score`, `criticality_breakdown`) back onto the task row every time a task is created or updated — build this as a small pipeline step, not a one-off script.
4. **Build `GET /maintenance/ranked`** returning tasks sorted by score descending, breakdown included in the response.
5. **(Optional, only if time allows)** Add a small learned correction layer: simulate a "historical outcome" dataset, train a small XGBoost regressor, and let it adjust the base score by a small additive amount (±10 points max) — never let the correction swamp the explainable base score.
6. **Write unit tests** with hand-crafted examples where you already know the correct ordering — e.g., a safety-flagged task overdue by 45 days must outrank a non-safety task overdue by 5 days. Assert this in code, don't just eyeball it.

### Common Mistakes to Avoid
- Letting the score depend on `submitted_priority` — this defeats the entire point of an independent AI-computed ranking.
- Mixing un-normalized values in the weighted sum (e.g., raw minutes next to a 0–100 score) — one term will silently dominate.
- Forgetting to persist the breakdown — the explainability screen in Phase 7 will have nothing to show.

### Definition of Done
Every task has a computed score and a stored breakdown; `GET /maintenance/ranked` returns a sensible order; unit tests pass; Member 3 can explain, in one sentence, why any given task got its score.

---

## Phase 4 — Find Jobs You Can Bundle Together
**Owner: Member 4**

### Sub-steps
1. **Review the `compatibility_matrix`** Member 2 seeded in Phase 2 — sanity-check it as a team before building logic on top of it.
2. **Write the bundling detector** at `optimization/bundling.py`: for tasks near the same block/section with overlapping `preferred_window`, check each pair against `compatibility_matrix`, and group compatible ones into candidate bundles.
3. **Output format:** `{bundle_id, block_id, task_ids: [...], combined_duration}`. Decide whether combined_duration is `max()` (tasks run in parallel) or `sum()` (sequential) based on the matrix's `conditions` field for that pair.
4. **Test both directions:** create 3 synthetic tasks (Track + Signal + Traction) that ARE compatible near the same block/window and confirm they get bundled; create 3 that are NOT compatible and confirm they correctly do NOT get bundled. Most teams only test the happy path — don't be most teams.
5. **Decide the pipeline order with Member 1/4:** bundling candidates should be pre-computed and passed into the OR-Tools model in Phase 6 as *candidates*, with the solver making the final call jointly with scheduling — don't let bundling logic silently force a schedule outside the solver's view.

### Common Mistakes to Avoid
- Treating "same section" as good enough for bundling without actually checking the compatibility matrix — this is the exact flaw flagged in the earlier plan review; don't reintroduce it here.
- Only testing the "should bundle" case and never the "should NOT bundle" case.

### Definition of Done
A demonstrable test case where 2+ cross-department tasks get correctly flagged as bundleable, and a test case where they correctly don't; both are unit-tested and callable from the optimization pipeline.

---

## Phase 5 — Factor In Train Traffic
**Owner: Member 4, supported by Member 2 for train/route data**

### Sub-steps
1. **Write `get_affected_trains(block_id, time_window)`** in `optimization/traffic_engine.py` — query `train_schedules` joined with `routes` for trains overlapping the candidate block's track/section and time window.
2. **Write `evaluate_alternate_capacity(route_id, time_window)`:** check `routes.corridor_type`. If `double-line`, look up `alternate_routes` and check whether the alternate is free in that window. If `single-line`, return `no_alternate_available` — do not fabricate a fake alternate.
3. **Write `recommend_traffic_response(block, affected_trains)`:** if alternate capacity exists, recommend rerouting specific trains; if not, recommend a shifted time window from within the task's `preferred_window`. Also handle the case where the alternate line exists but is *also* busy — fall back to reschedule, don't blindly recommend an unusable alternate.
4. **Return a structured result:** `{block_id, affected_train_ids, recommendation_type: "reroute"|"reschedule", details}` — this feeds directly into the explainability screen in Phase 7.
5. **Test both branches explicitly:** one double-line block with a genuinely free alternate (should recommend reroute); one single-line block (should recommend reschedule, never a fake reroute).

### Common Mistakes to Avoid
- Assuming every corridor has an alternate line — this was the exact gap flagged in the earlier plan review. Make sure the single-line branch is actually implemented and tested, not just a comment saying "handle this later."
- Recommending an alternate line without checking whether it's actually free in that window.

### Definition of Done
Both branches (reroute and reschedule) are implemented and each has at least one passing test demonstrating correct behavior.

---

## Phase 6 — Build the Scheduling Engine
**Owner: Member 4, paired with Member 1 for API wiring**

### Sub-steps
1. **Set up the OR-Tools CP-SAT model** at `optimization/scheduler.py`. Make these modeling decisions explicit in code comments, not just in your head:
   - **Decision variables:** an interval variable per task (start, duration, end) representing its scheduled block window; a boolean variable per candidate bundle indicating whether it's used.
   - **Hard constraints (must never be violated):**
     - `AddNoOverlap` across all tasks sharing the same physical block/track.
     - Safety-flagged or severely-overdue tasks must be scheduled within the current planning horizon (deadline constraint).
     - Bundled tasks share the same start/end interval when the bundle is used.
     - Resource constraints — a crew/equipment resource can't be double-booked.
   - **Objective function (weighted sum, in priority order):**
     - Term 1 (highest weight): minimize unresolved safety/overdue backlog.
     - Term 2 (second weight): minimize total estimated train delay, using Phase 5's output.
     - Term 3 (lower weight): maximize bundling count, minimize block count, maximize alternate-line usage.
   - Put the weight constants at the top of the file with a comment explaining each, so they're easy to find and tune later — don't bury magic numbers deep in the model.
2. **Implement two run modes** off the same core model function: `solve_weekly(tasks, horizon_days=7, lock_first_hours=48)` and `solve_monthly(tasks, horizon_days=30)`.
3. **Implement incremental re-optimization:** `resolve_incremental(existing_plan, new_event)` — pass the previous solution as a hint (`model.AddHint(...)`) and scope the re-solve to the affected corridor/tasks where possible, so it's demonstrably faster than a full rebuild.
4. **Set a solver time limit** (e.g., `solver.parameters.max_time_in_seconds = 30`) so a live demo can never hang — always return the best solution found so far.
5. **Wire it into the API asynchronously:** `POST /optimization/run` immediately returns a `run_id` and runs the solve in the background (FastAPI `BackgroundTasks` is enough for hackathon scale); `GET /optimization/{run_id}` polls for the result.
6. **Store the result** in `optimization_runs` with `input_snapshot_hash` and `output_hash` so it can later be verified as untampered.
7. **Test on your Phase 2 dataset:** confirm no two tasks overlap on the same block; confirm every safety-flagged task got scheduled; confirm at least one Phase 4 bundle actually got used in the output.

### Common Mistakes to Avoid
- No solver time limit — a misconfigured CP-SAT model can hang indefinitely, which is a genuinely bad thing to have happen live on stage.
- Accidentally adding a "hard" constraint as a soft objective term instead — write an automated test that actively tries to break each hard constraint and confirms the solver refuses.
- Uncommented magic-number weights that nobody remembers the reasoning behind three days later.

### Definition of Done
Both weekly and monthly solves complete within the time limit on your synthetic dataset; every hard constraint is verified by an automated test, not just visual inspection; incremental re-solve is demonstrably faster than a full solve on a modified scenario.

---

## Phase 7 — Prove It Works & Build the Dashboard
**Owner: Member 6 (simulation) and Member 5 (dashboard), Member 1 wires them together**

### Sub-steps — Simulation
1. **Build the SimPy model** at `simulation/corridor_sim.py`: corridor as a SimPy `Environment`, tracks as `Resource` objects, trains as processes requesting track access that get delayed if the track is occupied by a block or another train.
2. **Build two configs:** `run_baseline(tasks)` — simulate departments scheduling independently with no bundling/coordination (simple first-come scheduling); `run_optimized(plan)` — simulate using the Phase 6 output.
3. **Collect metrics** in each run: total simulated delay, number of separate blocks used, maintenance tasks completed, block utilization %, alternate-line utilization %.
4. **Build `POST /simulation/run`:** takes a `plan_id`, runs both baseline and optimized simulations, returns a comparison object.
5. **Test it:** confirm the optimized run shows measurably better numbers than baseline on your synthetic scenario. If it doesn't, that's a signal to go back and adjust Phase 6's objective weights — not a signal to adjust the simulation until the numbers look good.

### Sub-steps — Dashboard
6. **Set up pages** in `frontend/src/pages/`: `NetworkOverview.tsx`, `MaintenancePlanner.tsx`, `TrafficView.tsx`, `OptimizationResults.tsx`, `ApprovalView.tsx`.
7. **`MaintenancePlanner.tsx`:** table of ranked tasks from `GET /maintenance/ranked`, each row expandable to show the `criticality_breakdown` from Phase 3. This is the explainability view — it is not optional.
8. **`NetworkOverview.tsx`:** use `react-leaflet` to show the corridor, tracks, and blocks — a simplified schematic is fine if real geodata is too much for the timeline.
9. **`OptimizationResults.tsx`:** call `POST /simulation/run` and render baseline-vs-optimized metrics with `recharts`. These numbers must come from the live API response — never typed directly into the component.
10. **`ApprovalView.tsx`:** show the recommended plan with Approve / Modify / Reject buttons; Approve calls `POST /recommendations/{id}/approve`, which (Phase 8) also writes to the audit log.
11. **Style consistently** with Tailwind + shadcn/ui — same spacing, colors, and components across all five pages.

### Common Mistakes to Avoid
- Building the dashboard against fake/mocked JSON and only integrating with the real backend at the last minute — integrate early, even with ugly placeholder data, so integration bugs surface with time to fix them.
- Leaving example numbers hardcoded in JSX "just for now" and forgetting to remove them — this is exactly the fabricated-looking-demo risk flagged earlier.

### Definition of Done
A user can click through all five pages and see live backend data everywhere; changing the underlying synthetic data changes the optimization-results numbers, proving they're not hardcoded.

---

## Phase 8 — Lock It Down & Get Demo-Ready
**Owner: Member 6, with Members 1 and 5 wiring auth into backend/frontend; whole team for rehearsal**

### Sub-steps — Security
1. **Implement JWT auth:** login endpoint issues a short-lived (15 min) access token carrying `role` and `department` claims, plus a refresh token in an httpOnly cookie.
2. **Guard state-changing endpoints:** add a `Depends(require_role("approver"))` (or equivalent) on `POST /recommendations/{id}/approve` and similar endpoints, so only the correct role can call them.
3. **Add explicit Pydantic validation bounds** on every input field (e.g., `estimated_duration: int = Field(gt=0, le=1440)`) so bad input is rejected cleanly instead of crashing something downstream.
4. **Implement the audit log write** on every state-changing action via a small reusable `log_action(actor, action, entity, before, after)` helper, called from every relevant endpoint — not just the approval one.
5. **Lock down infrastructure:** Redis with `requirepass` set and bound to the internal Docker network only; Postgres with a dedicated `app_user` role scoped to only the tables the backend needs (never superuser).
6. **Add basic rate limiting** on `POST /optimization/run` and `POST /simulation/run` (an in-memory or Redis-backed limiter is enough for a hackathon).
7. **Confirm secrets hygiene:** `.env` is gitignored; run `git log -p | grep -i secret` (or similar) as a sanity check that nothing slipped into history.

### Sub-steps — Testing
8. **Write a constraint-safety test:** try to force two overlapping tasks onto the same block and assert the solver never returns a plan that overlaps.
9. **Run the full end-to-end flow at least twice as a team:** submit a task → see its score → see bundling → run optimization → see the simulation comparison → approve a plan → confirm it's in the audit log.

### Sub-steps — Demo Prep
10. **Write a 3–4 minute demo script** walking through Phases 2→7 live: submit a task, show its score and breakdown, run optimization, show a bundle and a traffic recommendation, show baseline-vs-optimized numbers, approve the plan. Rehearse it at least 3 times as a full team, timed.
11. **Prepare a short slide deck:** problem (1 slide) → your architecture (1 slide, reuse the diagram from the Master Implementation Plan) → what makes it different — bundling + traffic-awareness (1 slide) → live demo → impact numbers from your simulation (1 slide) → roadmap slide (this is where the Phase-3+ vision, like the earlier Digital-Twin idea, belongs).
12. **Prepare answers to the questions judges will actually ask:**
    - *"Is this trained on real Indian Railways data?"* → No — clearly labeled synthetic data, explain why (no real access), and what you calibrated it against.
    - *"What stops this from just being three separate schedulers?"* → Explain the shared resource pool in the optimizer and show the bundling proof case live.
    - *"How do you know your compatibility rules are safe?"* → Explain they're mentor-informed assumptions flagged for validation, not asserted facts.

### Common Mistakes to Avoid
- Skipping rehearsal — teams that haven't rehearsed almost always run over time or hit a live bug they didn't expect.
- Leaving a test account with a trivial password active in the demo build.
- Not having a ready answer for "is this real data" — it will come up.

### Definition of Done
Security checklist complete; full end-to-end flow run successfully at least twice; demo rehearsed at least 3 times within the time limit; the team has agreed answers to the three likely questions above.

---

## Master Checklist (tick through this once, at the very end)

- [ ] Repo, folder structure, and tooling set up; branch protection on `main`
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
- [ ] Full end-to-end flow tested at least twice
- [ ] Demo rehearsed at least 3 times, timed, with agreed answers to likely judge questions
