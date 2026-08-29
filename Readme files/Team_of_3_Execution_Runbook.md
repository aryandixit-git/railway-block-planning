# Team-of-3 Execution Runbook
## Step-by-Step Build Guide for a Three-Person Team

> Same 8 phases, same full scope as `Master_Implementation_Plan.md` and `Solo_Execution_Runbook.md` — nothing cut: the ML correction layer, real PostGIS geometry, the Redis-backed async job queue, MFA on approvals, all included. This version reorganizes the work across 3 people instead of 1 or 6, with a real parallel-track calendar since — unlike the solo plan — there's now genuine room to work on different pieces at the same time.

---

## Team Roles

| Role | Owns | Primary Phases |
|---|---|---|
| **Member 1 — Backend & Data Lead** | Schema, synthetic data, CRUD/API layer, async job infrastructure, JWT/RBAC/MFA, Redis+Postgres lockdown | 1 (co-led), 2, 6 (API wiring), 8 (security) |
| **Member 2 — AI/ML & Optimization Lead** | Criticality scoring, bundling logic, traffic engine, the OR-Tools scheduling engine itself | 1 (co-led), 3, 4, 5, 6 (core model), 8 (constraint tests) |
| **Member 3 — Frontend, Simulation & Demo Lead** | React dashboard (all 5 pages), SimPy simulation, audit-log UI wiring, demo coordination | 1 (co-led), 7, 8 (demo prep) |

Unlike the 6-person version, each of you owns a bigger, less-redundant slice — if one person gets stuck, a proportionally larger part of the project stalls. That makes the sync discipline below non-optional, not a nice-to-have.

---

## Team-of-3 Practices (do these throughout)

- **Agree on API/data contracts before both sides build against them.** Since Member 2 and Member 3 both build against Member 1's schema and endpoints before those endpoints are fully finished, lock down field names and response shapes on Day 1–2 (even as a shared doc) so nobody builds against a guess that turns out wrong.
- **Daily 10-minute sync, same time every day.** Not a status theater — specifically: what did you finish, what are you touching today, what do you need from someone else today. With 3 people, a silent blocker can burn a half-day before anyone notices.
- **Real git discipline now matters — this isn't the solo plan.** Feature branches per person, PRs reviewed by at least one other member before merging into `main`, and merge conflicts resolved the same day they appear, not batched up.
- **Each person writes the tests for their own module.** Member 1 tests the data/API layer, Member 2 tests the constraint-safety logic (this one especially — nobody else can verify a scheduling constraint is actually enforced), Member 3 tests the end-to-end UI flow and the simulation comparison.
- **Build against mocked data early, swap to live data as soon as it exists — don't wait.** Member 3 in particular should scaffold dashboard pages against placeholder JSON on Day 2, not wait until Member 1 and Member 2's APIs are "done."
- **Protect the Day 9–10 integration and rehearsal time.** It's tempting to let feature work bleed into it when someone's behind — resist; that time is what turns three separately-working pieces into one working demo.

---

## The Work Plan — 10 Working Days, Full Scope, Nothing Cut

Assume ~6–7 focused hours per person per day, plus the daily sync. This is meaningfully faster than the solo 13-day plan, but not a straight 3-way split of it — the optimizer core (Phases 3→4→5→6) is one connected pipeline Member 2 has to build in sequence regardless of headcount, so the calendar length is set by that critical path, not by total hours divided by three.

| Day | Member 1 (Backend & Data) | Member 2 (AI/ML & Optimization) | Member 3 (Frontend, Sim & Demo) | End-of-day sync |
|---|---|---|---|---|
| **1** | Read the Plan + PRD (joint); repo + folder structure; backend tooling (Python venv, FastAPI, SQLAlchemy, Alembic); `docker-compose.yml` skeleton | Read the Plan + PRD (joint); ML/optimization tooling (OR-Tools, scikit-learn, XGBoost); review and start drafting the compatibility matrix content | Read the Plan + PRD (joint); frontend tooling (Vite, Tailwind, shadcn/ui, react-leaflet, recharts); SimPy install | Confirm `docker-compose up` works for everyone; agree on API/data contract doc |
| **2** | Full 15-table schema; Alembic migration; synthetic data generator (sections/tracks/blocks incl. one single-line + one double-line, 20–30 tasks, 5–10 trains); hand-seed the compatibility matrix with Member 2's input | Draft the criticality-scoring formula and bundling/traffic-engine function signatures against the agreed schema; write unit test skeletons with hardcoded example data (not yet wired to the DB) | Scaffold all 5 React page shells + routing; build the SimPy corridor model structure (`Environment`, `Resource` objects) matching the planned corridor shape | Member 1 shares the finished, populated schema; Member 2 confirms formula/matrix logic lines up with real field names |
| **3** | CRUD endpoints for all major tables, tested via `/docs`; begin Redis + RQ worker infrastructure for Phase 6's async queue | Wire criticality scoring to the real DB (persist score + breakdown); build `GET /maintenance/ranked`; pass ordering unit tests; add the XGBoost correction layer (required, additive, capped ±10) | Build `MaintenancePlanner.tsx` and `NetworkOverview.tsx` against mocked data first; finish the SimPy baseline config (`run_baseline`) using Phase 2's synthetic data | Member 2's ranked endpoint goes live → Member 3 swaps `MaintenancePlanner.tsx` from mocked to live data |
| **4** | Finish the API layer; complete the Redis + RQ worker skeleton (queue exists, no real jobs yet); start Pydantic validation bounds across all endpoints | Build the bundling detector (Phase 4): compatibility-matrix check, both "should bundle" and "should NOT bundle" tests passing | Build `TrafficView.tsx` shell; continue baseline SimPy metrics collection; wire `NetworkOverview.tsx` to real section/track/block data | Bundling logic ready for Member 2's own next phase; Member 1's API stable enough for Member 3 to drop remaining mocks |
| **5** | Finish input validation; start the JWT auth skeleton (login endpoint, token issuing) — getting ahead on Phase 8 while backend is stable | Build the traffic engine (Phase 5): `get_affected_trains`, `evaluate_alternate_capacity` against real PostGIS geometry, `recommend_traffic_response`; test both single-line and double-line branches | Wire `TrafficView.tsx` to Member 2's output as it lands; add hooks in SimPy so the "optimized" comparison can plug in once Phase 6 exists | Member 2's traffic engine feeds `TrafficView.tsx` by end of day |
| **6** | Pair with Member 2 on the async optimization endpoints (`POST /optimization/run`, `GET /optimization/{run_id}`); continue JWT/RBAC buildout in parallel | Start the OR-Tools CP-SAT model: decision variables, all hard constraints, the 3-term weighted objective, commented weight constants; weekly + monthly run modes | Finish `OptimizationResults.tsx` and `ApprovalView.tsx` structurally (still against placeholder data); finalize consistent Tailwind/shadcn styling across all 5 pages | Confirm the async endpoint contract (request/response shape) between Member 1 and Member 2 before Member 2 goes heads-down on the solver |
| **7** | Continue supporting the async job wiring; verify results are stored correctly with `input_snapshot_hash`/`output_hash` | Finish the scheduler: warm-started incremental re-optimization, solver time limit, full constraint tests (no overlaps, safety tasks scheduled, a real bundle used) | Prep the SimPy "optimized" run config, ready to plug in Member 2's real output the moment it lands | Member 2's scheduling engine produces real output → Member 3 wires it into `OptimizationResults.tsx` and the optimized simulation comparison |
| **8** | Finish JWT/RBAC + **MFA on the approval endpoint**; lock down Redis (`requirepass`, internal network) and Postgres (least-privilege `app_user` role); rate limiting on `/optimization/run` and `/simulation/run` | Write the full constraint-safety test suite; assist Member 1 with any optimizer-related API issues that surface | Finish wiring `OptimizationResults.tsx` + `ApprovalView.tsx` to real data; implement the audit-log call on the frontend's Approve/Modify/Reject actions, using Member 1's `log_action` helper | Full stack should be live end-to-end by end of day — if it isn't, this is the punch-list for tomorrow morning |
| **9** | **All three:** full end-to-end run #1 together — submit a task → see its score → see bundling → run optimization → see the simulation comparison → approve a plan → confirm the audit log. Each person debugs issues in their own module first. | | | Team debrief: punch-list for Day 10 morning |
| **10** | **Morning (all three):** fix remaining punch-list items; full end-to-end run #2 with fresh eyes. **Afternoon (all three):** write the demo script, build the slide deck, rehearse at least 3 times as a team, agree on answers to likely judge questions. | | | Final check against the Master Checklist below — go/no-go |

---

## Phase Detail

The phases below carry the same technical content as `Solo_Execution_Runbook.md` — nothing about the schema, formulas, endpoints, or model structure changes with team size. What changes is who owns what and where the sync points are, which the calendar above already lays out. Full sub-step detail for each phase (exact fields, exact formula, exact constraints, exact endpoints) lives in `Solo_Execution_Runbook.md` Phases 1–8 and `Master_Implementation_Plan.md` §2–14 — read those alongside this calendar rather than duplicating hundreds of lines here. The team-specific additions are:

### Phase 2 (Member 1) — one addition
Coordinate the `compatibility_matrix` seed content with Member 2 before finalizing it — Member 2 is the one who'll actually build logic against it, and a mismatch here (e.g., missing a task-type pair Member 2 needs) is cheaper to catch on Day 2 than Day 4.

### Phase 3–5 (Member 2) — one addition
Since nobody else is reviewing this code as it's written, write the "should/should not" test pairs (Phase 3 ranking order, Phase 4 bundling, Phase 5 traffic branches) as you go, not at the end of each phase — they're your fastest way to catch a wrong assumption before it propagates into Phase 6.

### Phase 6 (Member 2, paired with Member 1) — one addition
Agree on the async job contract (`POST /optimization/run` request shape, `GET /optimization/{run_id}` response shape, including the `input_snapshot_hash`/`output_hash` fields) **before** Member 2 goes heads-down on the solver internals — renegotiating this contract mid-build is the single most common integration friction point on a 3-person team.

### Phase 7 (Member 3) — one addition
Build the dashboard against mocked data from Day 2 onward, and treat "swap this mock for the real endpoint" as a small, frequent task throughout Days 3–8, not a single big-bang integration on Day 8. A dashboard that's never been run against real data until the last day is where most demo-week bugs hide.

### Phase 8 (all three) — one addition
Security and audit logging touch every layer (Member 1's API, Member 2's optimizer output, Member 3's approval UI), so this is the one phase where all three of you should expect to be in the same code areas on the same day — plan for it, don't be surprised by it.

---

## Master Checklist (tick through this once, at the very end)

- [ ] Repo, folder structure, and tooling set up; branch protection on `main`, PR review in place
- [ ] All 15 tables created and populated with realistic (hand-crafted where it matters) synthetic data
- [ ] Every task has a computed, explainable criticality score — including the required ML correction layer
- [ ] At least one demonstrated "should bundle" and one "should NOT bundle" test case
- [ ] Both the double-line (reroute) and single-line (reschedule) traffic paths work and are tested, against real PostGIS geometry
- [ ] Weekly and monthly plans both generate successfully within the solver time limit, via the Redis-backed async queue
- [ ] Every hard constraint has a passing automated test proving it can't be violated
- [ ] Incremental re-optimization is demonstrably faster than a full rebuild
- [ ] Baseline-vs-optimized simulation runs live and drives every number on the dashboard
- [ ] All five dashboard pages work against live backend data, not mocked JSON
- [ ] Auth, RBAC, **MFA on the approval endpoint**, audit logging, and infra lockdown (Redis/Postgres) are all in place
- [ ] Full end-to-end flow tested at least twice by the whole team
- [ ] Demo rehearsed at least 3 times as a team, timed, with agreed answers to likely judge questions
