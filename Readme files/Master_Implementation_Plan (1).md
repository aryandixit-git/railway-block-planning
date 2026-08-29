# Master Implementation Plan
## AI-Powered Unified Block Planning System — SIH26027 (Ministry of Railways)

---

## 0. Synthesis Notes — What Was Kept, Fixed, and Removed

| Source | Kept because it's genuinely strong | Fixed because it was a real gap | Removed because it caused a conflict |
|---|---|---|---|
| **Uploaded team plan** | Concrete schema, API, tech stack, 36-hour build breakdown; SimPy baseline-vs-optimized validation; Traffic & Route Engine (alternate-line evaluation); explicit safety boundary statement | Self-reported `priority` field → replaced with an AI-computed criticality score; no weekly/monthly output → added; no named TMS/SMMS/TDMS/BDMS/COA mapping → added; undefined bundling "compatibility" → made an explicit matrix; no re-optimization path → added event-triggered warm-start | "Minimize total train delay" as the sole primary objective → demoted to a co-objective, subordinate to safety/criticality (see §5) |
| **My Idea 1 plan** | Explicit criticality-scoring layer; weekly/monthly horizons; explainability-by-design; named source-system integration; risk/KPI framework | Lack of concrete architecture/schema/stack → replaced with the team plan's concrete design; no simulation-validation mechanism → adopted SimPy layer; no traffic/alternate-route modeling → adopted Traffic & Route Engine | Nothing structural — mostly under-specified, not wrong |

The result below is one system, not two glued together: a single optimizer core, one data model, one security posture, and one objective function that resolves the conflict between "maximize asset availability" (the PS's literal ask) and "minimize train delay" (the team plan's chosen proxy).

---

## 1. System Overview & Design Principles

**One-line description:** An AI-assisted railway block coordination system that scores maintenance work by criticality, jointly optimizes Track/Signal/Traction blocks with train-traffic impact, bundles compatible work into shared windows, and produces explainable weekly and monthly plans for human approval.

**Design principles (non-negotiable across the build):**
1. **Explainable by default** — every ranked task and every scheduled slot has a visible "why."
2. **Human-in-the-loop, always** — the system recommends; it never auto-commits a plan or touches signaling/interlocking/routing.
3. **One shared optimizer, not three siloed schedulers** — Track, Signal, and Traction compete for the same block-window resource pool by construction.
4. **Safety and overdue-criticality are hard constraints**, not soft preferences that a delay-minimizing objective can quietly override.
5. **Multi-horizon by default** — every plan run produces both a locked near-term view and a rolling strategic view, not a single snapshot.
6. **Validated, not asserted** — every impact number shown to a judge or planner comes from a live baseline-vs-optimized simulation.

---

## 2. Architecture

```
TMS ─┐
SMMS ─┼─► Unified Data Layer ─► Criticality/Prioritization Engine (AI/ML)
TDMS ─┘                                     │
                                             ▼
COA (corridor + timetable + goods forecast) ─► Compatibility & Bundling Engine
                                             │
                                             ▼
                                   Traffic & Route Engine
                                   (train conflicts, alternate-line capacity)
                                             │
                                             ▼
                                   Joint Optimization Engine (OR-Tools CP-SAT)
                                             │
                              ┌──────────────┴──────────────┐
                              ▼                              ▼
                     Weekly Plan (locked)          Monthly Plan (rolling)
                              │                              │
                              └──────────────┬───────────────┘
                                             ▼
                          Simulation Validator (SimPy: baseline vs optimized)
                                             ▼
                            Explainability Layer (factor breakdown per task)
                                             ▼
                              Planner Dashboard (React) → Approve/Modify/Reject
                                             ▼
                     Audit Log (tamper-evident) ──► feedback loop refines scoring weights
```

### Component Responsibilities

| Component | Responsibility | New vs. carried over |
|---|---|---|
| Unified Data Layer | Normalizes TMS/SMMS/TDMS defect feeds + COA corridor/timetable/goods data into one schema | Carried over, extended with `source_system` tagging |
| Criticality/Prioritization Engine | Computes a transparent criticality/urgency/impact score per task | **New** — this is the actual "AI/ML prioritization" the PS asks for |
| Compatibility & Bundling Engine | Checks task-type pairs against an explicit compatibility matrix before proposing a shared block | Carried over, now with the matrix defined instead of assumed |
| Traffic & Route Engine | Evaluates affected trains, checks alternate/parallel-line capacity, falls back to timing optimization when no alternate line exists | Carried over, extended with the single-line fallback path |
| Joint Optimization Engine | CP-SAT solve over the shared resource pool; hard constraints for safety; weighted co-objectives | Carried over, objective function rewritten (§5) |
| Weekly/Monthly Plan Generator | Runs the same optimizer at two horizon configs | **New** |
| Simulation Validator | SimPy baseline-vs-optimized comparison, drives every metric shown in the demo | Carried over |
| Explainability Layer | Per-task factor breakdown; per-plan metric summary | Extended from concept-level to a required, always-on layer |
| Planner Dashboard | Approve/Modify/Reject, per-task drill-down | Carried over |
| Audit Log | Tamper-evident record of every state-changing action | **New** |

---

## 3. Data Model

Builds directly on the team plan's schema, with explicit source-system tagging, criticality fields, plan-horizon entities, and integrity fields added.

| Entity | Key fields | Notes |
|---|---|---|
| `RailwaySection` → `Track` → `Block` | section_id, track_id, block_id, geometry, availability | Unchanged from team plan |
| `SignalAsset`, `TractionAsset` | asset_id, block_id, status | Unchanged |
| `MaintenanceTask` | task_id, **source_system** (TMS/SMMS/TDMS), asset_type, section_id, block_id, **submitted_priority**, **computed_criticality_score**, **criticality_breakdown** (JSON: criticality/urgency/impact/weights), estimated_duration, required_resources, preferred_window, dependencies, safety_constraints, **compatibility_group**, status | `computed_criticality_score` is the field the optimizer actually uses — `submitted_priority` is kept only as an input signal, not the decision |
| `Train`, `TrainSchedule` | train_id, **train_category** (passenger/goods, from COA/goods forecast), type, priority, route, planned movement times | `train_category` added to explicitly represent the goods-forecast input the PS names |
| `Route`, `AlternateRoute` | route_id, corridor_type (single-line/double-line) | `corridor_type` added to drive the single-line fallback |
| `Resource` (Crew, Equipment) | resource_id, availability | Unchanged |
| `CompatibilityMatrix` | task_type_a, task_type_b, compatible (bool), conditions | **New** — replaces the undefined "compatibility check" |
| `Plan` | plan_id, **horizon_type** (weekly/monthly), generated_at, locked_until, status | **New** — makes multi-horizon a first-class concept |
| `OptimizationRun` | run_id, input_snapshot_hash, solver_version, **output_hash**, metrics | `input_snapshot_hash`/`output_hash` added for tamper-evidence |
| `AuditLog` | actor_id, action, entity, before_state, after_state, timestamp, plan_version_hash | **New** — closes the accountability gap |

---

## 4. AI/ML Layer — the Actual "AI/ML Prioritization" the PS Asks For

This is the layer the team plan was missing. It directly answers Expected-Solution point 2: *"Uses AI/ML algorithms to prioritize and schedule maintenance tasks based on criticality, urgency, and impact on asset availability."*

- **Criticality Scoring Sub-Model:** a transparent weighted scorecard — `score = w1·criticality_class + w2·urgency(overdue_days) + w3·availability_impact`. Every score is stored with its factor breakdown, so the dashboard can show "ranked #2 because: safety flag +40, 12 days overdue +25, blocks a trunk corridor +20."
- **Optional learned correction layer:** once historical outcome data exists, a gradient-boosted correction term can adjust the base score — kept as an additive layer on top of the transparent scorecard, not a replacement, so explainability survives.
- **Prediction models (scikit-learn/XGBoost, optional):** expected delay, disruption severity, maintenance duration — feed into the optimizer's cost function as inputs, never as decision-makers.
- **Explicit rule:** no LLM anywhere in the decision path. If an LLM is used at all, it's for generating the planner-facing narrative summary of a plan already produced by the optimizer — never for scheduling logic.

---

## 5. Optimization Model — the Objective-Function Fix

This is the single most important merge decision, since the two source plans disagreed here.

**Hard constraints (non-negotiable, enforced by CP-SAT, never optimized away):**
- Safety-flagged and regulatory-mandated maintenance must be scheduled within its safety window.
- No overlapping block allocations on the same track/corridor.
- Resource capacity and block-duration limits respected.
- Bundling only allowed within the `CompatibilityMatrix`.

**Co-objectives (weighted, tunable, in priority order):**
1. **Minimize weighted overdue/safety-criticality backlog** — i.e., maximize asset availability. This is the PS's literal primary ask and gets the higher default weight.
2. **Minimize total train delay/disruption** — the team plan's objective, kept as a strong second-priority term, since it's how availability translates into operational value.
3. **Secondary:** maximize bundling rate, minimize block count/duration, maximize alternate-line utilization, minimize resource idle time.

When (1) and (2) conflict — e.g., delaying a safety-critical task would reduce train delay — the hard constraints in the first bullet mean (1) always wins; the solver is optimizing *how* to minimize delay *given* that critical maintenance happens, not *whether* it happens.

**Solver:** OR-Tools CP-SAT as the core, with a time-boxed fallback to a heuristic (simulated annealing) if problem size threatens the solve-time budget; warm-start capability for incremental re-optimization.

---

## 6. Multi-Horizon Planning

Closes the gap where the team plan only produced single-scenario runs.

- **Weekly plan:** near-term, execution-ready. First 24–48 hours locked once approved; remainder of the week semi-flexible.
- **Monthly plan:** rolling, strategic, revisited every time a new weekly plan locks in.
- Both run through the same optimizer core with different time-window constraints — no separate codepath.
- **Event-triggered re-optimization:** an emergency block, defect escalation, or timetable change triggers a fast, warm-started re-solve scoped to the affected corridor/window, not a full rebuild. This closes the staleness gap in the team plan.

---

## 7. Bundling & Compatibility Engine

- **Compatibility Matrix:** an explicit task-type-pair × conditions table, built with domain-mentor input before any bundling logic runs — treated as a hard constraint, not an assumption. (This is the concrete artifact the team plan was missing.)
- **Bundling Opportunity Detector:** identifies candidate task groups sharing a block window and checks them against the matrix before the optimizer considers merging them.

---

## 8. Traffic & Route Engine

Kept from the team plan as a genuine strength, with the single-line gap closed.

- Identifies trains affected by a candidate block.
- Where the corridor is double/multi-line: evaluates alternate-line capacity and possible train movement.
- **Single-line fallback (new):** where no alternate line exists, the engine instead recommends timing/window optimization (off-peak scheduling, minimal-disruption windows) rather than rerouting — so the majority-case network topology isn't silently unhandled.
- Computes conflict/delay impact per candidate plan, feeding the optimizer's second co-objective.

---

## 9. Simulation & Validation Layer

Kept from the team plan — this is the credibility mechanism for every number shown to judges or planners.

- SimPy models the corridor: trains, blocks, maintenance windows, queues, alternate-line usage.
- Compares a baseline (no coordination) plan against the optimized plan.
- Metrics: total simulated delay, block count, maintenance completed, block utilization, alternate-line utilization, asset-availability indicator, **bundling rate**.
- **Rule:** every metric shown on the dashboard or in the pitch deck must be generated live from this layer for the demo scenario — never a hardcoded placeholder.

---

## 10. Explainability & Human-in-the-Loop Layer

- Every scheduled task shows its factor breakdown (criticality, urgency, impact) next to its rank.
- Every plan shows: recommendation, live simulation metrics, and an Approve / Modify / Reject control.
- Overrides are always available and are logged as feedback signal to refine scoring weights over time.
- **Explicit safety boundary (unchanged from team plan, kept verbatim in spirit):** the system recommends feasible plans; it does not automatically control signaling, interlocking, or train routing. Final operational and safety decisions remain with authorized personnel.

---

## 11. Security Architecture

The F.2 hardening checklist, built into the design rather than bolted on afterward.

| Layer | Control |
|---|---|
| Auth | RBAC via JWT claims (department + role), enforced per-endpoint; short-lived access token + httpOnly/Secure/SameSite refresh cookie; MFA/step-up on the approval endpoint |
| API | Async, rate-limited, queued optimization/simulation runs (job ID + poll, never a blocking unthrottled call); strict Pydantic validation with bounds/enums on every field |
| Database | Parameterized queries only (SQLAlchemy + GeoAlchemy2); least-privilege DB role for the backend; `ST_IsValid` + vertex-count checks on geometry ingestion; encryption at rest; TLS on all DB connections; automated encrypted backups with tested restores |
| Redis | Internal network only; AUTH/ACL required; never publicly exposed; TLS if it crosses a network boundary |
| Containers | Non-root users; minimal base images; vulnerability scanning (e.g., Trivy); secrets via env/secret manager, never baked in |
| Network | Explicit CORS allow-list; CSRF protection on cookie-based state changes; TLS everywhere via reverse proxy; HSTS |
| Integrity | Append-only, tamper-evident audit log for every state-changing action; each `OptimizationRun` output hashed/signed and verified at approval time |
| Dependencies | `pip-audit`/`npm audit` or Snyk/Dependabot in CI; pinned versions; maintained SBOM |
| Testing | Mandatory unit/property-based tests asserting hard constraints are never violated (no overlapping blocks, no incompatible bundling); CI gate before any deploy |

---

## 12. Named Source-System Mapping

Closes the gap where the team plan never tied its generic model back to the PS's actual named systems.

| Real system (from the PS) | Feeds into | Data |
|---|---|---|
| **TMS** (Track Management System) | `MaintenanceTask` where `source_system = TMS` | Track defects, overdue tasks |
| **SMMS** (Signalling Maintenance & Management System) | `MaintenanceTask` where `source_system = SMMS` | Signal defects, overdue tasks |
| **TDMS** (Traction Distribution Management System) | `MaintenanceTask` where `source_system = TDMS` | Traction/OHE defects, overdue tasks |
| **COA** (Control Office Application) | `Block`, `TrainSchedule`, `Route` | Corridor/block availability, train timetable, goods-train forecast |
| **BDMS** (Block & Disconnection Management System) | Upstream/parallel to this system | The existing manual block-request workflow this system coordinates and augments, not replaces |

---

## 13. Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| Frontend | React + TypeScript | Carried over |
| UI | Tailwind CSS + shadcn/ui | Carried over |
| Backend | Python + FastAPI | Carried over |
| Optimization | Google OR-Tools (CP-SAT) | Carried over, objective function rewritten (§5) |
| AI/ML | Custom criticality scorecard + optional scikit-learn/XGBoost | Scorecard is **new**; prediction models carried over as optional |
| Database | PostgreSQL + PostGIS | Carried over, least-privilege roles added |
| Cache/Queue | Redis | Carried over, locked-down configuration added |
| Simulation | SimPy | Carried over |
| Visualization | Leaflet | Carried over |
| Auth | JWT / OAuth2 | Carried over, RBAC + MFA design added |
| Deployment | Docker | Carried over, hardening added |
| API docs | FastAPI / OpenAPI | Carried over |
| Security tooling | Trivy, pip-audit/npm audit, CI test gates | **New** |

---

## 14. Build Plan

**Pre-finale idea-round prep:** use the 4-day sprint plan already built in the companion analysis document (`SIH26027_Block_Planning_Analysis.md`, Section D).

**36-hour on-site MVP build (if shortlisted for the finale) — updated with the fixes:**

| Hours | Focus |
|---|---|
| 0–4h | Synthetic network, DB schema (incl. `CompatibilityMatrix`, `Plan`, `AuditLog`), 5–10 trains, maintenance tasks tagged by source system |
| 4–9h | FastAPI + DB + core APIs + RBAC/JWT skeleton |
| 9–13h | Criticality Scoring Sub-Model (scorecard + factor breakdown) |
| 13–20h | OR-Tools: hard constraints, co-objective weighting, bundling via compatibility matrix, weekly + monthly run modes |
| 20–24h | Traffic & Route Engine incl. single-line fallback |
| 24–28h | SimPy baseline-vs-optimized simulation |
| 28–33h | React dashboard: plan view, per-task explainability, Approve/Modify/Reject |
| 33–35h | Integration, audit logging wired end-to-end, live-metric check (no hardcoded numbers) |
| 35–36h | Demo polish, PPT, judge Q&A prep |

---

## 15. Explicit MVP Scope Boundary

**In scope:** everything in §2–§11 for one small synthetic corridor (single or double-line), 5–10 trains, Track/Signal/Traction tasks.

**Out of scope for the hackathon (state this proactively, don't let it look like an oversight):**
- Real-time signaling/interlocking/train-routing control
- Nationwide or multi-zone optimization
- Microservices/Kubernetes, blockchain, mobile apps
- LLM as a scheduling decision-maker
- Any unlabeled "AI" claim — every AI/ML claim must trace to either the criticality scorecard or the optional prediction models, never asserted vaguely

---

## 16. KPIs (carried over from the companion analysis document, unchanged)

| Category | KPI | Target Signal |
|---|---|---|
| Security | % of data access authenticated/authorized; audit-log completeness | 100% coverage |
| Reliability | Schedule feasibility rate; system uptime | High feasibility; 99.5%+ at pilot scale |
| Throughput | Corridor utilization; tasks scheduled per cycle; bundling rate | Rising vs. manual baseline |
| Maintainability | Test coverage; time to onboard a new data source | High coverage; days not months |
| Cost | Infra cost per division/month; reduction in manual coordination hours | Positive ROI vs. manual BDMS coordination |
