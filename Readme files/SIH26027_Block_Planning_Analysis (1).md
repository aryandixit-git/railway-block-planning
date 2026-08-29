# SIH26027 — AI-Powered Automatic Block Planning for Indian Railways
### Detailed Problem Analysis, Roadmap, Sprint Plan & Recommendation

> Ministry: Railways · Track: Software · Theme: Smart Automation · Prize: ₹1,00,000 · Portal: sih.gov.in
> Current SIH 2026 stage (as of Aug 27, 2026): idea/prototype submission window ahead of national screening — the 36-hour build sprint only applies later if the team is shortlisted for the Grand Finale. This plan targets a strong **idea-round prototype + pitch**, not the finale build.

---

## A) Problem Statement Summary

Indian Railways' fixed-infrastructure maintenance (Engineering/Track, Traction Distribution, Signal & Telecom) is planned **independently by each department**, with maintenance blocks/disconnections requested manually through BDMS. Defect and overdue-maintenance data lives in siloed systems — **TMS** (track), **SMMS** (signalling), **TDMS** (traction/OHE) — while corridor/block availability sits in **COA**, which also holds the train timetable and goods-train forecast. Because none of this is integrated, block allocation is uncoordinated, corridors are under- or over-booked, and asset downtime is higher than it needs to be.

**Ask:** Build an AI system that (1) integrates defect/maintenance data with corridor availability, timetable, and goods forecast; (2) uses AI/ML to prioritize maintenance by criticality, urgency, and asset-availability impact; (3) optimizes block scheduling across departments to maximize uptime; (4) outputs both **weekly** (tactical) and **monthly** (strategic) block plans.

---

## B) Detailed Analysis

### Objectives
- Unify defect/overdue-task data from TMS, SMMS, TDMS with COA's corridor calendar, timetable, and goods forecast into one data model.
- Score and rank maintenance work by criticality, urgency, and downtime/safety impact.
- Generate conflict-free, multi-department block schedules that maximize corridor utilization and asset uptime.
- Produce both weekly (execution-ready) and monthly (rolling/strategic) plans.

### Constraints
- No public API access to real BDMS/COA/TMS/SMMS/TDMS data — a prototype will necessarily run on **synthetic/simulated data** modeled to look realistic.
- The domain is safety-critical: a scheduling error (e.g., silently deferring a safety-flagged defect) has real consequences, so full autonomy is not appropriate — the system must stay **decision-support**, with a human controller able to review/override.
- Corridor allocation follows zone/division-specific operating rules and traffic-control protocols that a hackathon team cannot fully replicate; the prototype should model *generalizable* constraints (block duration limits, non-overlap, traffic windows) rather than claim full regulatory compliance.
- Departments currently use incompatible data formats and codes — schema harmonization is itself a nontrivial design problem, not just plumbing.
- Real corridor conditions change dynamically (train delays, emergency blocks, weather); a static weekly/monthly plan alone isn't enough — the system needs a re-optimization path.

### Risks
- **Data risk:** synthetic data that doesn't reflect real defect/traffic distributions could make the optimizer look better than it would in production — flag this explicitly to judges rather than overstating readiness.
- **Trust/adoption risk:** controllers and department engineers won't adopt a scheduler they can't interrogate — an opaque "black box" score is a real failure mode.
- **Over-scoping risk:** many teams will build three separate per-department schedulers instead of one that jointly optimizes across departments — that's the actual differentiator in this PS and the easiest thing to under-deliver on.
- **Staleness risk:** a plan generated once a week/month is fragile if it can't absorb an emergency block or a timetable change without a full re-run.

### Risk Mitigation Strategies
| Risk | Mitigation | Design Implication |
|---|---|---|
| **Data** | Hard interface boundary between optimizer and data source; calibrate synthetic generator params against public figures (Railway Board reports, CAG audits); stress-test the optimizer across several synthetic distributions instead of one cherry-picked dataset. | Swapping synthetic → real feeds later is a config change, not a rewrite. Pitch shows robustness under varied assumptions, not a single "it works" run. |
| **Trust/adoption** | Default to a transparent weighted scorecard, not an opaque learned ranker; show a factor breakdown next to every ranked task ("+40 safety flag, +25 overdue days, +20 trunk-corridor impact"); controller override always available and logged as a feedback signal; system stays advisory (proposes, never auto-commits) until a track record exists. | Trust is solved as a UX/workflow problem, not a model-accuracy problem. Explainability is built in, not bolted on. |
| **Over-scoping** | Model block-windows as **one shared resource pool** all three departments' tasks compete for, not three independent pools; build the cross-department bundling proof-of-concept on Day 1–2, not Day 3, as the demo centerpiece; track bundling rate live throughout the build. | Prevents silent drift into three siloed schedulers under time pressure — joint optimization is structural, not aspirational. |
| **Staleness** | Two-layer plan: a locked near-term window (24–48h, execution-committed) + a rolling flexible window (rest of week/month); trigger re-optimization on events (emergency block, escalation, timetable change), not on a fixed clock; warm-start the solver from the prior solution so re-plans are incremental. | Re-optimization touches only the affected corridor in seconds, not a full rebuild — directly demoable as the Day-4 what-if scenario. |

### Feasibility, Novelty, Impact
- **Feasibility (high for a prototype):** the scheduling core maps cleanly onto well-understood constrained-optimization problems (resource-constrained scheduling), solvable with open-source tools (Google OR-Tools CP-SAT, PuLP) — no exotic ML required to get a working demo. Prioritization can start as a transparent multi-criteria scoring model and be upgraded to a learned model later.
- **Novelty:** the individual pieces (defect tracking, block request systems) already exist across CRIS platforms; the novelty is the **cross-department optimization + bundling layer** — deliberately scheduling track, signal, and OHE work into shared block windows on the same corridor to reduce the total number of blocks needed. That's the part of the ask ("efficiently coordinating multi-department activities") most teams will skip.
- **Impact:** this is a ministry-sponsored PS with a direct deployment pathway through CRIS if it performs well; even a partial reduction in redundant block requests translates to more available running time on high-density corridors — a metric Railways cares about a great deal.

### Scalability, Security, Robustness, Cost, Time-to-Delivery
| Dimension | Assessment |
|---|---|
| **Scalability** | Design as a multi-tenant service keyed by zone/division from day one, even if the demo only shows one division — retrofitting this later is expensive. |
| **Security** | This sits adjacent to real-time train control data. RBAC by department/role, encryption in transit/at rest, and full audit logging aren't optional — they're what CRIS will ask about first in any real pilot conversation. |
| **Robustness** | Must degrade gracefully: missing feed → flag and fall back to last-known-good data, not silent failure; every AI-generated plan needs a manual-override path. |
| **Cost** | Software-only, open-source optimization stack keeps build cost low; production cost scales mainly with number of divisions onboarded and real-time data feed frequency. |
| **Time-to-delivery** | A convincing prototype is realistic in the 4-day window below using synthetic data; a real pilot integration (data governance + security sign-off + one division) is a multi-month effort well beyond hackathon scope — be upfront about this distinction in the pitch. |

### Clarifying Questions / Ambiguities (would resolve with the PS mentor or portal FAQ)
1. Will Railways/CRIS provide any sample/synthetic TMS, SMMS, TDMS, or COA datasets for the hackathon, or is realistic mock data entirely on the team?
2. Is there an existing departmental criticality classification (e.g., a safety category A/B/C for defects) the prioritization model should align with, or is the team expected to define its own scoring rubric?
3. Should the system ever auto-commit a block plan, or must every plan always route through a human controller for final approval — this materially changes the UI/workflow design.
4. Is goods-train forecast data expected as a structured feed, or only as a coarse capacity estimate?

---

## C) Roadmap (by Phase)

**Phase 1 — Foundation & Data Integration**
- Define a unified schema spanning defect/overdue records (TMS/SMMS/TDMS), corridor calendar (COA), timetable, and goods forecast.
- Build mock connectors and generate a realistic synthetic dataset (defect types, overdue durations, safety flags, corridor windows).
- Ship a consolidated dashboard: maintenance backlog + corridor calendar in one view (this alone demonstrates the "integration" ask).

**Phase 2 — AI Prioritization & Optimization Engine**
- Multi-criteria scoring model: criticality × urgency (overdue duration) × asset-downtime impact, with a transparent, explainable weighting.
- Constraint-based block-allocation optimizer assigning ranked tasks to available corridor windows, respecting non-overlap, block-duration limits, and traffic windows from the timetable/goods forecast.
- Cross-department **bundling logic** — the key differentiator — combining compatible track/signal/OHE work into shared block windows.

**Phase 3 — Multi-Horizon Planning, Trust & Deployment Readiness**
- Extend to weekly (near-term, high-confidence) and monthly (rolling, revisable) horizons.
- Add an explainability view ("why this task, why this slot") and a manual-override workflow for controllers.
- Simulate what-if scenarios (emergency block insertion, train delay) and re-optimize.
- Add RBAC, audit trail, and a one-division pilot integration plan with defined KPIs.

---

## D) Working Timeline — 4-Day Sprint Plan

| Day | Focus | Key Deliverables |
|---|---|---|
| **Day 1** | Scope & data foundation | Pick 1–2 sample divisions/corridors for the demo; design the unified schema; generate synthetic TMS/SMMS/TDMS defect data + COA corridor calendar + timetable + goods forecast; lock tech stack (e.g., Python/FastAPI, OR-Tools CP-SAT, React dashboard); draft architecture diagram. |
| **Day 2** | Prioritization engine | Build the multi-criteria scoring model; validate rankings against a handful of hand-crafted realistic scenarios; stand up mock API connectors unifying the four data sources. |
| **Day 3** | Optimization & scheduling | Build the constraint-based block allocator; add multi-department conflict resolution and the bundling logic; produce a first end-to-end **weekly** block plan on sample data. |
| **Day 4** | Multi-horizon, UI, pitch | Extend to a rolling **monthly** plan; finish the dashboard (backlog, corridor calendar, generated plan, explainability panel); demo one what-if re-optimization scenario; assemble the SIH idea-round pitch deck (problem, architecture, differentiator, impact/KPI slide) and demo script. |

---

## E) Proposed Ideas

### Idea 1 — Unified Block Intelligence Platform *(recommended core build)*
Three-layer architecture:
1. **Integration layer:** normalized data model ingesting TMS/SMMS/TDMS defects + COA corridor availability, timetable, and goods forecast.
2. **Prioritization layer:** hybrid rule-based + ML multi-criteria ranking (criticality, urgency, downtime impact), designed to be explainable and progressively refinable as historical outcome data accumulates.
3. **Optimization layer:** constraint solver (e.g., OR-Tools CP-SAT or a heuristic like simulated annealing under time pressure) allocating ranked tasks to corridor windows, with explicit **cross-department bundling** to cut the total number of blocks needed.

*Why:* maps one-to-one onto all four points of the "Expected Solution," is achievable end-to-end in 4 days on synthetic data, stays explainable (important for a safety-critical, human-in-the-loop system), and its bundling mechanic is the part of the brief most competing teams are likely to miss.

### Idea 2 — Digital-Twin + Adaptive (RL-style) Planner *(stretch/roadmap layer, not the sprint core)*
A simulated corridor+asset environment where a learned policy (reinforcement learning, or an RL-inspired heuristic if time-constrained) adapts scheduling decisions to shifting traffic patterns over rolling horizons, benchmarked against Idea 1's optimizer as an explainable fallback.

*Why:* higher novelty and long-run impact ceiling — it can discover bundling and slack-absorption patterns organically rather than by hand-tuned rules — but carries real training/validation overhead and weaker explainability, which is risky given the safety-critical domain and a 4-day window. Best pitched as a **Phase 3+ vision slide**, not something to actually build during the sprint.

### Risks & Limitations — Idea 1 (Unified Block Intelligence Platform)
| Risk/Limitation | Why it matters | How to overcome it |
|---|---|---|
| **Solve-time blowup at scale** — a joint multi-department formulation is a bigger search space than three independent schedulers; CP-SAT/ILP can get slow as divisions/tasks grow. | A demo that runs fine on one division may not scale to zonal level without engineering work. | Time-boxed solving (return best-found solution within a fixed limit); decompose by corridor/zone where interactions are minimal; solve division-by-division and reconcile boundary conflicts. |
| **Static scoring misses interaction effects** — a hand-tuned weighted scorecard can't automatically see that a moderately-urgent defect on a soon-to-be-congested corridor deserves a boost. | Rankings can be "locally correct but globally suboptimal." | Layer a lightweight learned correction term on top of the base rule-based score once historical data exists — hybrid, not full black-box, so explainability survives. |
| **Bundling-compatibility assumptions** — merging track+signal+OHE work into one block window requires real safety/isolation compatibility rules the team won't fully know. | Overstating bundling feasibility misrepresents real-world readiness to judges/mentors. | Model bundling as an explicit compatibility matrix built with mentor/domain input (which task-type pairs can safely co-occur), and flag it as an assumption, not a fact, in the pitch. |
| **Cold-start weights** — without historical outcome data, criticality/urgency/impact weights are essentially best-guess. | Ranking quality is only as good as manually chosen numbers. | Calibrate initial weights with a domain mentor; run a sensitivity analysis showing how rankings shift under different weightings; wire up the override-feedback loop so weights improve as real outcomes accumulate. |
| **Legacy integration effort underestimated** — TMS/SMMS/TDMS/COA are likely non-standard, possibly API-less, batch-export systems. | Hackathon-scale adapters can create a false sense of "integration solved." | Isolate each source behind its own adapter module in the architecture; state plainly in the pitch that real integration is a phased, multi-month systems effort, not a weekend build. |
| **Doesn't self-improve** — a classical rules+optimizer stack needs manual re-tuning as seasonal/traffic patterns shift. | Left alone, it slowly drifts out of calibration. | Schedule periodic (e.g., quarterly) weight-recalibration as an explicit roadmap item rather than implying the system learns on its own. |

### Risks & Limitations — Idea 2 (Digital-Twin + Adaptive Planner)
| Risk/Limitation | Why it matters | How to overcome it |
|---|---|---|
| **Data/training hunger** — RL needs substantial interaction data to converge; 4 days can't produce a well-trained agent from scratch. | A rushed "trained" agent in the demo would be unconvincing or misleading. | Don't train a full agent in the sprint. Build the digital-twin simulator itself (valuable and demoable on its own) and use RL-inspired heuristics or a small illustrative pre-trained scenario, clearly labeled "proof of concept." |
| **Weak explainability** — a learned policy can't easily answer "why did you schedule it this way" the way a scorecard can. | Serious limitation in a safety-critical, human-in-the-loop domain, not just a UX gap. | Never let the policy decide alone — it proposes, and Idea 1's transparent constraint/rules layer verifies feasibility and generates the human-readable justification. |
| **Reward-gaming / specification risk** — a naive "maximize uptime" reward can teach the agent to systematically dodge hard-to-schedule but safety-critical tasks. | A known, serious RL failure mode, worse here because of the safety stakes. | Enforce safety-flagged tasks as hard constraints outside the reward function (non-negotiable), not just weighted reward terms; validate extensively against adversarial scenarios before trusting output. |
| **Simulation-to-reality gap** — a twin tuned on synthetic data may not transfer to real operations. | Could look great in the demo and fail in a real pilot. | Use the twin as a what-if / scenario-exploration tool for planners first, not a live scheduler, until validated against real pilot data across multiple cycles. |
| **Simulator + validation overhead** — building a correctly-behaving simulator is itself a bigger undertaking than Idea 1's direct optimizer, and validating a learned agent's safety is much harder than validating explicit constraints. | Easy to under-scope and run out of time. | Narrow the twin to a single corridor with simplified dynamics for the hackathon; explicitly label it a Phase 3+ capability requiring dedicated future investment. |
| **Judge skepticism** — RL claims are hard to verify live in a short demo and can read as vaporware if oversold. | Can hurt credibility of the whole submission if overstated. | Present it modestly as a roadmap/vision slide with a small toy-scenario demo, not as a core claim of what's already working. |

### Idea 1 vs Idea 2 — Complete Differences
| Dimension | Idea 1: Unified Block Intelligence Platform | Idea 2: Digital-Twin + Adaptive Planner |
|---|---|---|
| Core technique | Multi-criteria scoring + constraint/heuristic optimization (CP-SAT, simulated annealing) | Simulated environment + learned/adaptive policy (RL or RL-inspired heuristics) |
| Explainability | High — every decision traceable to explicit weighted factors | Low-to-moderate — policy decisions are inherently harder to interrogate |
| Data/training needs | Low to start; improves later with historical data | High — needs substantial simulated or real interaction data |
| 4-day buildability | High — deliverable end-to-end in the sprint | Low — only a scoped proof-of-concept twin is realistic |
| Adaptability to changing patterns | Manual/periodic re-tuning of weights | Can adapt organically, in theory, given enough training |
| Safety suitability | High — deterministic, constraint-enforced, auditable | Lower without strict guardrails — reward-gaming risk |
| Deployment maturity | Near-term pilot-ready | Multi-phase R&D before pilot-ready |
| Role in the recommended solution | Core, deployed system | Future/vision layer, proposal-generator augmenting Idea 1 |
| Validation approach | Test against explicit constraints/scenarios — straightforward | Extensive scenario + sim-to-real validation — harder |
| Compute/infra needs | Modest — solver runs on demand | Higher — simulation + training infrastructure |
| Pitch/judging fit | Concrete, demoable, trustworthy | Ambitious vision — must be scoped modestly to avoid overselling |

**Bottom line:** Idea 1 is what you build and defend; Idea 2 is what you show as the horizon. Treating them as sequential (Idea 1 now, Idea 2 as the Phase 3+ evolution) rather than competing avoids the failure mode of either under-delivering a rushed RL demo or looking unambitious with only a rules-based system.

---

## Final Recommendation & Unified Roadmap

**Pursue Idea 1** as the buildable core: MCDM-based prioritization + constrained optimizer + cross-department bundling, with a human-approval workflow throughout. Position **Idea 2** as the forward-looking "what this becomes at scale" slide in the pitch — it signals ambition without over-committing engineering risk in a 4-day window.

*(With only this single problem statement in scope, the "best overall choice" collapses to this recommendation — there's nothing else to compare it against.)*

### Scalable, Secure Rollout Path Beyond the Hackathon
- **MVP (this sprint):** single-division synthetic-data prototype, classical optimizer, dashboard.
- **Pilot:** connect to a real BDMS/COA test environment for one division; add RBAC, audit logs, and a mandatory human-approval step.
- **Scale:** multi-tenant service per zone/division, event-driven pipeline to absorb real-time COA changes, continuous-learning refinement of the prioritization weights.
- **Long-term:** predictive (not just reactive) planning by ingesting condition-trend/IoT sensor data where available, plus the digital-twin/adaptive layer from Idea 2.

### Core KPIs

| Category | KPI | Target Signal |
|---|---|---|
| **Security** | % of data access authenticated/authorized; audit-log completeness | 100% coverage, zero unlogged access |
| **Reliability** | Schedule feasibility rate (plans needing zero manual rework); system uptime | High feasibility rate; 99.5%+ uptime at pilot scale |
| **Throughput** | Corridor utilization rate; tasks scheduled per cycle; block-bundling rate | Rising utilization and bundling rate vs. manual baseline |
| **Maintainability** | Test coverage; time to onboard a new department/data source | High coverage; onboarding measured in days, not months |
| **Cost** | Infra cost per division/month; reduction in manual coordination hours | Positive ROI vs. current manual BDMS coordination effort |

---

## F) Review of the Team's Detailed Implementation Plan

*Reviewing the uploaded "Full Project Analysis," "System Design," and "Recommended Technology Stack" documents — a concrete, dev-ready spec: React+TS / FastAPI / PostgreSQL+PostGIS / OR-Tools / SimPy / Redis, with a full data model, API design, and 36-hour build plan.*

### F.1 — Flaws in the Implementation Idea

| Flaw | Why it matters | Fix |
|---|---|---|
| **Primary objective is "minimize total train delay,"** with maintenance completion only a secondary objective. | Can quietly deprioritize high-criticality/overdue maintenance that happens to have low train-traffic overlap (e.g., an off-peak-window defect) — works against the PS's actual primary ask (asset downtime/availability). | Make safety-critical/overdue maintenance a **hard constraint or heavily-weighted term**, not just a secondary objective; delay minimization should optimize *among* eligible maintenance windows, not override which tasks get scheduled. |
| **Bundling "compatibility" is asserted, never defined** — no compatibility matrix for which Track/Signal/Traction task types can safely share a block. | A judge or mentor asking "how do you know these two jobs can run in the same window?" has no concrete answer in the docs. | Define an explicit compatibility matrix (task-type pairs × allowed/disallowed) built with a domain mentor, and treat it as a hard constraint in OR-Tools, not an assumption. |
| **Assumes an alternate/parallel line always exists.** | Large parts of the IR network are single-line; the plan is silent on that (majority) case. | Explicitly scope the MVP to double-line-equivalent corridors and state single-line handling as a named future-work item — don't let it look like an oversight. |
| **No weekly/monthly multi-horizon output** — architecture is a single `POST /optimization/run` producing one recommended plan. | The original PS explicitly asks for block plans "over multiple time horizons — weekly and monthly." This is a direct, checkable gap against the ask. | Add two run modes: a **weekly** run (locked, execution-ready) and a **monthly** run (rolling, revisable), both hitting the same optimizer with different constraint windows. |
| **`priority` is a self-reported input field** on `MaintenanceTask`, not something the AI computes. | Gameable (departments can always mark their own work "high priority"), and weak against the PS's explicit ask #2: "AI/ML prioritizes based on criticality, urgency, and impact." | Add an independent criticality-scoring sub-model (transparent weighted scorecard, à la Idea 1) that computes or at least validates/adjusts submitted priority — this becomes the actual "AI/ML prioritization" the PS is asking for. |
| **No explicit mapping to the PS's named systems** (TMS, SMMS, TDMS, BDMS, COA) — the data model is generic ("maintenance requests," "asset_type"). | Judges are scoring against a PS that names these systems specifically; an unmapped generic model risks reading as disconnected from the brief. | Explicitly label data sources in the pitch/schema: TMS → Track tasks, SMMS → Signal tasks, TDMS → Traction/OHE tasks, COA → corridor/timetable/goods-forecast, BDMS → the block-request layer being augmented. |
| **No re-optimization/staleness handling** — one-shot batch runs only. | An emergency block or delay cascade has no described path to trigger a fast incremental re-plan (same staleness risk flagged earlier for Idea 1). | Add an event-triggered re-optimization path, warm-started from the prior solution, alongside the batch weekly/monthly runs. |
| **Demo metrics on the mockup (−32% impact, 34% delay reduction, 27% utilization) must be wired live to SimPy output.** | Under time pressure it's easy to hardcode illustrative numbers into the UI and forget to connect them — which reads as fabricated the moment a judge asks "show me that live." | Treat the baseline-vs-optimized comparison as a required, always-live demo step, never a static mockup value. |

### F.2 — Technical Vulnerabilities in the System Design & Tech Stack, and Fixes

| Layer | Vulnerability | Risk | Fix |
|---|---|---|---|
| **Auth** | JWT/OAuth2 named, but no RBAC, token-storage, or MFA design specified. | Any authenticated user could potentially reach sensitive endpoints; tokens in browser storage are XSS-stealable. | Encode role/department as claims in the JWT and enforce them server-side per route; short-lived access token + refresh token in an httpOnly/Secure/SameSite cookie (never localStorage); step-up MFA specifically on the approve endpoint. |
| **API** | `POST /optimization/run` is compute-heavy with no throttling or async pattern shown. | A few concurrent calls (malicious or just careless) can exhaust backend compute — a real DoS vector. | Make it an async job (return a job ID, poll for result) behind a queue with rate limiting; cap solver time/complexity per request. |
| **API** | No explicit input-validation strategy beyond "FastAPI." | Adversarial/malformed input (negative durations, huge dependency graphs, oversized geometries) can crash or stall the solver. | Strict Pydantic schemas with bounds/enums on every field; reject before it ever reaches OR-Tools or PostGIS. |
| **Data (Postgres/PostGIS)** | Query approach for spatial data isn't specified; no least-privilege DB role mentioned. | If raw SQL is used anywhere: SQL injection. A compromised backend with a superuser DB role = full data compromise. | Parameterized queries only (SQLAlchemy + GeoAlchemy2); a backend DB role scoped to just the required tables/operations; `ST_IsValid` + vertex-count checks on geometry ingestion. |
| **Data (Postgres)** | No encryption-at-rest or backup strategy mentioned. | Data exposure if disk or backups are compromised. | Encryption at rest, TLS on all DB connections, automated encrypted backups with periodically *tested* restores. |
| **Data (Redis)** | Listed for caching/queues with no auth or network-exposure design. | Open, unauthenticated Redis instances are one of the most common real-world breach vectors. | Bind to the internal network only, require AUTH/ACL, TLS if it ever crosses a network boundary, never expose the port publicly. |
| **Infra (Docker)** | No container-hardening details. | Root containers, bloated images, and secrets baked into images are common, exploitable Docker misconfigurations. | Non-root container users, minimal base images, image vulnerability scanning (e.g., Trivy), secrets injected via env/secret manager — never baked in. |
| **Infra (React↔FastAPI)** | No CORS/CSRF/TLS policy specified. | Cross-origin abuse; CSRF on state-changing endpoints; plaintext traffic. | Explicit CORS allow-list (no wildcard), CSRF tokens if using cookie auth, TLS everywhere via a reverse proxy (Nginx/Traefik) + HSTS. |
| **Trust/Integrity** | No audit trail for approve/modify/reject; no integrity check on the recommendation a planner sees. | No accountability trail; a stale or altered recommendation could be approved unnoticed — serious in a safety-adjacent workflow. | Append-only, tamper-evident audit log (actor, timestamp, before/after state, plan version); hash/sign each `optimization_run` output and verify it at approval time. |
| **Dependencies** | OR-Tools, SimPy, scikit-learn/XGBoost, npm packages — no scanning/pinning mentioned. | Supply-chain vulnerabilities, especially relevant given the eventual safety-adjacent deployment target. | `pip-audit`/`npm audit` or Dependabot/Snyk in CI; pinned versions; maintain an SBOM. |
| **Testing** | No mention of tests for constraint/safety logic. | A solver bug could silently produce an unsafe or overlapping schedule that goes unnoticed until an incident review. | Mandatory unit/property-based tests asserting hard constraints are never violated (no overlapping blocks, no incompatible bundling); CI gate on these tests before any deploy. |

### F.3 — Comparison: My Idea 1 vs. the Uploaded Plan

| Dimension | My Idea 1 (Unified Block Intelligence Platform) | Uploaded Plan (Team's Design) |
|---|---|---|
| Primary optimization objective | Maximize asset uptime / minimize downtime (matches PS wording directly) | Minimize total train delay (a strong proxy, but reframes the PS's stated primary objective) |
| AI/ML role in prioritization | First-class layer: explicit weighted-scorecard/MCDM ranking | Priority is a submitted input field; ML is optional, mostly for delay/duration prediction |
| Named-system integration (TMS/SMMS/TDMS/BDMS/COA) | Explicit, named in the integration layer | Generic — not mapped to the PS's actual named systems |
| Weekly + monthly horizons | Explicit (locked near-term + rolling strategic layer) | Not addressed — single-scenario optimization runs |
| Bundling/compatibility handling | Named as a required design element; compatibility matrix flagged as needed | Central to the architecture (Block Opportunity Engine) but the compatibility rules themselves are undefined |
| Traffic/alternate-route impact modeling | Not included | Genuine strength — dedicated Traffic & Route Engine evaluating train conflicts and alternate-line capacity |
| Validation/demo mechanism | Described conceptually (what-if scenarios) | Concrete and stronger — SimPy baseline-vs-optimized simulation with measurable metrics |
| Explainability to planner | Explicit factor breakdown per task | Approval screen shows plan + delay/utilization metrics, but not a per-task "why" breakdown |
| Tech stack / dev-readiness | Deliberately stack-agnostic, strategy-level | Fully specified and buildable: schema, API, stack, 36-hour plan |
| Safety framing | General human-in-the-loop principle | Explicit, domain-credible boundary statement (no auto signaling/interlocking/routing control) |
| Re-optimization/staleness handling | Named as a required design element (event-triggered, warm-started) | Not addressed |
| Security/audit design | KPI-level targets only | Detailed stack named, but no RBAC/audit/hardening specifics (see F.2) |

**Verdict:** The uploaded plan is the stronger *implementation-ready engineering spec* — its schema, API, tech stack, and especially its SimPy-based baseline-vs-optimized validation are more mature and demo-credible than anything in Idea 1, and its Traffic & Route Engine adds real value the original idea didn't have. But it has three concrete fidelity gaps against the literal PS ask: no AI-computed criticality scoring (priority is just accepted as input), no weekly/monthly multi-horizon output, and no explicit mapping to the PS's named source systems. My Idea 1 covers exactly those three gaps but is far less buildable as written.

**Recommendation:** Use the uploaded plan as the base architecture — don't rebuild it. Graft in three patches: (1) an independent criticality-scoring sub-model instead of trusting submitted priority, (2) explicit weekly + monthly run modes on the optimizer, (3) explicit TMS/SMMS/TDMS/BDMS/COA labeling in both the schema and the pitch narrative. Then apply the F.2 hardening checklist — RBAC, async/rate-limited optimization runs, DB/Redis lockdown, audit logging — before treating this as pilot-ready. That combination is stronger than either document alone.

