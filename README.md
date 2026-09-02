---
title: SAMANVAY
emoji: 🚆
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

<!--
  The YAML block above is Hugging Face Spaces configuration and must stay at the
  very top of this file (it renders as a small metadata table on GitHub, which
  is harmless). It tells Spaces to build the repo-root Dockerfile and expose
  port 7860. See DEPLOY.md for the full deploy walkthrough.
-->

# Unified Block Planning System — SIH26027

AI-powered, cross-department railway block planning (Ministry of Railways · Software · Smart Automation).
**Decision-support only** — it never controls signalling, interlocking, or routing. All data is **synthetic**.

This repo contains **Member 1's slice (Backend & Data Lead)** and **Member 3's slice
(Frontend, Simulation & Demo)** of the Team-of-3 plan, plus frozen interface stubs so
Member 2 can plug in without renegotiating contracts.

## What's here (Member 1 — Backend & Data Lead)

| Area | Files | Runbook phase |
|---|---|---|
| Infra skeleton | `infra/docker-compose.yml`, `infra/Dockerfile.backend`, `infra/init-db.sql`, `.env.example`, `.gitignore` | 1 |
| 15-table schema | `backend/app/models.py` + Alembic (`backend/migrations/`) | 2 |
| Synthetic data + hand-seeded compatibility matrix | `data/generate_synthetic_data.py` | 2 |
| CRUD + ranked API | `backend/app/routers/{catalog,maintenance}.py` | 2–3 |
| Async job infra (Redis + RQ) | `backend/app/{queue,worker,jobs}.py`, `routers/{optimization,simulation}.py` | 6 |
| Auth / RBAC / MFA, audit log, rate limiting | `backend/app/security/`, `routers/{auth,recommendations}.py`, `limiter.py` | 8 |
| DB-free unit tests | `backend/tests/test_member1.py` | 3 & 8 |

## What's here (Member 3 — Frontend, Simulation & Demo)

| Area | Files | Runbook phase |
|---|---|---|
| React + TS console (5 views) | `frontend/` (see `frontend/README.md`) | 7 |
| SimPy baseline-vs-optimized corridor model | `simulation/corridor_sim.py` | 7A |
| Simulation tests (pure + `importorskip('simpy')` DES) | `backend/tests/test_member3.py` | 7A |
| Demo runbook | `DEMO_SCRIPT.md` | 8 |

The frontend is fully wired to the live backend endpoints for traffic recommendations,
audit logs, plan schedules, optimization, simulation, approvals, and verification. No
mock adapters remain.

## Ownership boundaries (frozen contracts — don't change the shapes)

- **`optimization/scheduler.py` → `solve(request, db) -> {plan_id, metrics, solver_version}`** — Member 2 (OR-Tools). **Implemented** (CP-SAT scheduler with all constraints and objectives).
- **`simulation/corridor_sim.py` → `run_comparison(plan_id, db) -> {baseline, optimized}`** — Member 3 (SimPy). **Implemented** (discrete-event, with an analytic fallback when SimPy isn't installed).
- **`backend/app/services/criticality_scoring.py`** — reference implementation of the Phase 3 formula so the backend is functional today; Member 2 extends it (XGBoost correction layer). Keep the `(score, breakdown)` return shape.

## Run it (Docker — recommended)

Requires Docker Desktop (on Windows this needs the WSL2 backend — `wsl --install`, then reboot).

**First-run for teammates (M2 / M3) — do this once, or the seed step fails:**

```bash
cp .env.example .env
```

Then edit `.env` and set real values for these (the `.env` is gitignored — never commit it):

- `JWT_SECRET_KEY` — generate one: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
- `POSTGRES_SUPER_PASSWORD` — any strong password
- `REDIS_PASSWORD` — any strong password; **also update it inside `REDIS_URL`** (same value)
- `ALEMBIC_DATABASE_URL` — its password **must equal `POSTGRES_SUPER_PASSWORD`** (it's the superuser URL used only for schema creation / seeding)
- Leave `APP_DB_PASSWORD` / the `DATABASE_URL` password as `change_me_app_pw` **unless** you also change the literal in `infra/init-db.sql` — the two must match.

> Why two DB URLs: the running API connects as the least-privilege `app_user` (DML only, **no** `CREATE`). Schema creation and the synthetic-data seeder need DDL, so they use `ALEMBIC_DATABASE_URL` (superuser). This is intentional (Master Plan §11).

Then bring it up and seed:

```bash
cd infra
docker compose --env-file ../.env up --build
```

```bash
docker compose exec backend python -m data.generate_synthetic_data
```

- API + Swagger UI: http://localhost:8000/docs
- Demo logins: `planner1 / Demo@12345`, `approver1 / Demo@12345` (approver has MFA; TOTP secret `JBSWY3DPEHPK3PXP`).

## Run it (local, without Docker)

You need Python **3.11** (host has 3.14, which fights several pinned wheels), a local Postgres+PostGIS, and Redis.

```bash
cd backend
python -m venv venv && source venv/Scripts/activate   # Windows Git Bash
pip install -r requirements.txt
# point DATABASE_URL / REDIS_URL in ../.env at your local services, then:
alembic revision --autogenerate -m "initial schema"
alembic upgrade head
python -m data.generate_synthetic_data
uvicorn app.main:app --reload
# in a second terminal, start the worker:
python -m app.worker
```

## Tests

```bash
cd backend && pytest        # DB-free: scoring order, breakdown math, audit hash chain
```

## Security notes (Master Plan §11 — already wired)

- RBAC per endpoint via JWT role claims; short-lived (15 min) access tokens.
- Step-up **MFA (TOTP) required to approve** a plan; stale-plan approval blocked via `output_hash` check.
- Append-only, **hash-chained audit log**; `GET /audit/verify` recomputes the chain.
- Rate limiting on `/optimization/run` and `/simulation/run`; strict Pydantic bounds on all inputs.
- Least-privilege `app_user` DB role; Redis behind `requirepass`, bound to loopback.
- `.env` is gitignored — **never commit real secrets**. The `init-db.sql` literal password is a dev default; use a secret manager for any pilot.

> Planning docs live in `Readme files/` (PRD, Master Plan, analysis, runbooks).
