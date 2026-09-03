# Deploying SAMANVAY

Two ways to put this app in front of someone. Both are free.

| | Option 1 — Render + Upstash + Vercel | Option 2 — Cloudflare Quick Tunnel |
|---|---|---|
| **URL** | `https://<project>.vercel.app`, permanent | `https://<random>.trycloudflare.com`, new every run |
| **Needs** | 3 free accounts, no card | Docker Desktop, nothing else |
| **Runs on** | Render + Vercel + Upstash | Your machine, while `deploy/serve.sh` runs |
| **Cold start** | ~1 min after 15 idle minutes | None |
| **Solve speed** | Shared-CPU free instance, hits the time cap | Full local CPU |
| **Best for** | A link you can send and forget | Live demos and judging |

Option 1 is set up entirely from three dashboards — the four files it needs
(`render.yaml`, `deploy/render-build.sh`, `deploy/render-start.sh`, `vercel.json`)
are already in the repo. For no public link at all, just the app on this machine
against the working tree, see [Running it locally](#running-it-locally).

---

# Option 1 — Render + Upstash + Vercel (free, permanent URL)

Vercel's CDN serves the SPA, one free Render web service runs the API **and** the RQ
worker, and Upstash provides the Redis the queue needs.

| | |
|---|---|
| **Cost** | ₹0 — Vercel Hobby + Render free + Upstash free |
| **Cold starts** | Render spins down after 15 idle minutes; the next request waits ~1 min |
| **Database** | SQLite baked into the Render build artifact, reseeded on every deploy |
| **Runtime writes** | Lost on spin-down — approvals, audit rows and new plans don't survive |
| **Solve quality** | Worse than local: the free instance hits the wall-clock cap before proving optimality |

## 1. Upstash — Redis (2 min)

1. https://console.upstash.com → **Create Database** → Redis → pick the region
   nearest Singapore (Render's free Indian-adjacent region).
2. Open it → **Connect** → copy the **`rediss://…`** URL. TLS, not the REST URL.

## 2. Render — API + worker (5 min)

1. https://dashboard.render.com → **New** → **Blueprint** → connect this repo.
   Render reads `render.yaml` → **Apply**.
2. It asks for the one value it can't generate: paste the Upstash URL as
   **`REDIS_URL`**. `JWT_SECRET_KEY` is generated for you.
3. The first build takes 5–10 minutes — ortools, scipy and xgboost are large
   wheels, and the demo database is seeded at the end of it.
4. Note the host it goes live on: `https://samanvay.onrender.com`, or
   `samanvay-XXXX.onrender.com` if that name was taken. Check it:

```bash
curl https://samanvay.onrender.com/health
```

`{"status":"ok","env":"production"}` means the API and its database are up.

## 3. Vercel — the SPA (3 min)

**First put your real Render host in `vercel.json`.** The `/api` rewrite ships
pointing at `https://samanvay.onrender.com`; if that isn't your service, every
screen in the app will be empty:

```json
{ "source": "/api/:path*", "destination": "https://YOUR-SERVICE.onrender.com/:path*" }
```

Then https://vercel.com/new → import the repo → **Deploy**. Leave every build
setting alone — framework, install command, build command and output directory all
come from `vercel.json`. No environment variables: the SPA's API base already
defaults to `/api` (`frontend/src/lib/api.ts:31`) and the rewrite forwards it to
Render with the prefix stripped.

## 4. Point Render back at Vercel (1 min)

Render service → **Environment** → set **`CORS_ORIGINS`** to your Vercel domain
(`https://<project>.vercel.app`). With the `/api` rewrite in place the browser only
ever talks to Vercel, so CORS never comes into play — but a stale value here is a
failure waiting for the day someone removes the rewrite.

Log in with the [demo accounts](#demo-accounts) below.

## What runs where

```
Vercel CDN         frontend/dist         /        -> the SPA
                                         /api/*   -> rewrite to Render, prefix stripped
Render (free web)  uvicorn 0.0.0.0:$PORT  the API
                   app.worker             RQ worker: optimization, simulation
                   demo.db                SQLite, seeded during the build
Upstash            Redis                  the job queue, nothing else
```

Both Render processes share one container on purpose: **the free plan has no
`type: worker`.** It covers web services, static sites, Postgres and Key Value —
nothing that runs a background process. So `deploy/render-start.sh` starts the
worker next to uvicorn, and exits non-zero if *either* dies: an API whose worker is
dead still passes `/health` and still accepts solves, which then sit at `queued`
forever. Better a restart than that.

## Before you demo on this

- **The first hit after 15 idle minutes wakes the service (~1 min), and Vercel's
  edge gives up on a rewrite before that** — so that first page load can 504. Open
  `https://<your-service>.onrender.com/health` a couple of minutes beforehand; each
  request keeps it warm for another 15.
- **Free instance-hours are 750/month per workspace and a month is 744 hours.** A
  cron pinger keeping the service permanently awake therefore eats the entire
  monthly allowance. Reasonable on demo day, not as a standing setting.
- **Writes don't survive a spin-down.** `demo.db` lives in the container
  filesystem; the seeded dataset always returns (it's in the build artifact) but an
  approval or a freshly solved plan does not. To keep them: create a free Render
  Postgres, set `DATABASE_URL` on the service, and seed it once by hand — it needs
  PostGIS (`backend/app/models.py:74`, `infra/init-db.sql:9`) and the free database
  expires 30 days after creation.
- **Plans are weaker than the ones you get locally.** The cap is
  `SOLVER_MAX_SECONDS × max(1, horizon_days // 7)` → 30 s weekly, 120 s monthly,
  and a shared-CPU instance spends all of it without reaching the optimality proof
  a laptop reaches in well under a second. The plan is still feasible and still
  respects every constraint; it just isn't proven optimal. Say that rather than
  claiming otherwise.
- **`RQ_WITH_SCHEDULER=0` is deliberate.** RQ's scheduler polls Redis about once a
  second for `enqueue_in`/`enqueue_at` jobs. Nothing in this app enqueues one, and
  that poll alone is ~2.6M commands a month against Upstash's 500K free budget.
  Off, the worker costs a few thousand a month.
- **`PYTHON_VERSION=3.11.9` is deliberate too** — ortools 9.11 and xgboost 2.1
  publish no wheels for Render's newer default, and the build dies looking for them.

## Troubleshooting (Option 1)

**Render build fails, `No matching distribution found` for ortools or xgboost** —
`PYTHON_VERSION` was changed or dropped from `render.yaml`. Those wheels need 3.11.

**Deploy log ends at `[start] FATAL: REDIS_URL is not set`** — the Blueprint prompt
was skipped. Service → Environment → paste the Upstash `rediss://` URL.

**Every screen is empty; the browser console shows 404s on `/api/…`** — the rewrite
destination in `vercel.json` isn't your Render host. Fix it and push; Vercel
redeploys on the commit.

**Login works, then everything 500s** — the service woke without a database.
`[start] no database at …` in the Render log means the build artifact lost
`demo.db`; redeploy with **Clear build cache**.

**Runs stay `queued`** — the worker isn't reaching Redis. The Render log should show
`*** Listening on optimization, simulation` right after `[start] launching RQ
worker`; a wrong Upstash URL surfaces as a connection error there instead.

**The service restarts in a loop** — one of the two processes is dying and
`render-start.sh` is taking the other down with it. The line above the restart says
which went first.

**`503` with `x-render-routing: no-server`** — spun down, or the workspace is out of
free instance-hours for the month. Render → workspace → usage.




---

# Option 2 — Cloudflare Quick Tunnel (from your machine)

One Docker container runs the entire app — SPA, API, Redis, RQ worker, Nginx — and
a Cloudflare Quick Tunnel puts it on a public HTTPS URL. No accounts, no signups,
no billing, nothing to configure.

| | |
|---|---|
| **Public URL** | `https://<random-words>.trycloudflare.com`, HTTPS, works from any network |
| **Cold starts** | None — the container is already warm |
| **Resources** | Your machine's CPU and RAM, so solves run at full speed |
| **Database** | SQLite inside the container, reseeded on every start |
| **Lifetime** | The URL dies when you close the launcher, and is different every run |
| **Requirement** | Your machine stays on and connected |

---

## Prerequisites

- **Docker Desktop**, running.
- `cloudflared` is optional. If it isn't on your `PATH`, the `cloudflare/cloudflared`
  Docker image is used instead — nothing to install.

On Windows, run the command below from **Git Bash** (it ships with Git for Windows).
`START-SAMANVAY.bat` does *not* do this any more — it now runs the working tree
locally, with no container and no public link; see
[Running it locally](#running-it-locally).

---

## Quick start — bash (Linux, macOS, Git Bash)

```bash
bash deploy/serve.sh
```

That builds the image, starts the container, waits for the API to report healthy,
and then opens the tunnel:

```
==> building samanvay:local (first build takes several minutes)
==> starting samanvay on port 7860
==> waiting for the API to come up (seeding the demo database)..... ok
{"status":"ok","env":"production"}
==> local:  http://localhost:7860   (login planner1 / Demo@12345)
==> opening the Cloudflare tunnel — look for the https://<name>.trycloudflare.com line
...
|  https://pollution-photo-memories-maps.trycloudflare.com                     |
```

Open that URL — or hand it to anyone else — and log in as `planner1` /
`Demo@12345`.

The first build takes several minutes (`ortools`, `scipy`, `pandas` and `xgboost`
are large wheels, and the frontend is compiled in a separate stage). Later runs
reuse Docker's layer cache.

### Options

| Command | Use when |
|---|---|
| `bash deploy/serve.sh` | Normal run: rebuild, restart, tunnel |
| `bash deploy/serve.sh --no-build` | Nothing changed in the code — skips the build |
| `bash deploy/serve.sh --local-only` | Demoing on this machine only, no public URL |

Unlike the `.bat`, this script leaves the printed URL for you to read out of
cloudflared's own banner and does not tear the app down for you.

### Shutting down

Ctrl-C ends the **tunnel** only. The container keeps running, so you can reopen a
tunnel without a rebuild (`bash deploy/serve.sh --no-build`). To stop the app:

```bash
docker rm -f samanvay
```

---

## Demo accounts

| Username | Password | Role | Notes |
|---|---|---|---|
| `planner1` | `Demo@12345` | Planner | Best starting view |
| `engineer1` | `Demo@12345` | Engineer | |
| `controller1` | `Demo@12345` | Controller | |
| `approver1` | `Demo@12345` | Approver | **MFA** — TOTP secret `JBSWY3DPEHPK3PXP` |
| `auditor1` | `Demo@12345` | Auditor | Audit log + chain verify |

Seeded by `data/generate_synthetic_data.py` (`random.seed(26027)`, so the dataset is
identical every run) — on every container start under Option 2, and during the
Render build under Option 1.

---

## How the container is wired (Option 2)

`Dockerfile` builds the SPA in a `node:20-slim` stage, then copies it into a
`python:3.11-slim` runtime alongside the backend. `deploy/start.sh` boots four
processes and hands the foreground to Nginx:

```
redis-server            queue broker, in-memory only (--save "")
generate_synthetic_data creates the schema and seeds it (blocking)
app.worker              RQ worker, optimization + simulation queues
uvicorn 127.0.0.1:8000  API, internal only
nginx :7860             public: / -> SPA, /api/ -> uvicorn   [foreground]
```

`deploy/nginx.conf` strips the `/api` prefix via the trailing slash on
`proxy_pass http://127.0.0.1:8000/`, matching the Vite dev proxy's
`rewrite: (p) => p.replace(/^\/api/, "")`. That's why the SPA needs no
`VITE_API_BASE_URL` — its default of `/api` is already correct.

Everything runs as UID 1000, so Nginx's pid/log/temp paths and the SQLite file all
live in `/tmp`. **Don't move the database back under `/home/user/app`** — `WORKDIR`
creates that directory as root, the runtime user can't create a new file in it, and
SQLite fails with `unable to open database file`.

---

## Security notes

Either way the app ends up **public and unauthenticated at the edge** — anyone with
the link reaches the login page. Fine for a demo on seeded data, but:

- Don't leave a Quick Tunnel open longer than the demo. The URL is unguessable but
  not private, and Cloudflare terminates TLS.
- Rotate `Demo@12345` and the TOTP secret `JBSWY3DPEHPK3PXP` before any real pilot;
  both are public in this repo.
- `JWT_SECRET_KEY` falls back to the insecure development default in
  `backend/app/config.py`. `render.yaml` sets a generated one (`generateValue: true`),
  so this only bites Option 2 — pass a real one there:
  ```bash
  docker run -d --name samanvay -p 7860:7860 -e JWT_SECRET_KEY="$(python -c 'import secrets;print(secrets.token_urlsafe(48))')" samanvay:local
  ```
- The in-app MFA QR setup builds its image via the third-party `api.qrserver.com`,
  so the provisioning URI (containing the TOTP secret) leaves your machine.
- The SPA keeps its 15-minute access token in `sessionStorage`
  (`frontend/src/lib/api.ts`) — a deliberate demo tradeoff; production wants an
  httpOnly refresh cookie.
- Under Option 1 the API is also reachable directly on its `onrender.com` host, not
  only through Vercel's rewrite. Same login wall, but the rate limit is what stands
  between that host and a burst of solves.

---

## Troubleshooting (Option 2)

**`error during connect: ... dockerDesktopLinuxEngine: The system cannot find the
file specified`** — Docker Desktop isn't running. Start it and wait for the whale
icon to settle.

**`Bind for 0.0.0.0:7860 failed: port is already allocated`** — an old container is
still up: `docker rm -f samanvay`.

**Tunnel prints `ERR Unable to reach the origin service ... dial tcp [::1]:7860`** —
nothing is listening on that port. Check the container is actually up
(`docker ps`); if it exited, `docker logs samanvay` has the reason.

**`unable to open database file` in `docker logs samanvay`** — `DATABASE_URL` was
pointed somewhere the non-root user can't write. It must stay under `/tmp`.

**Login works but every panel says "Not authenticated"** — the access token expires
after 15 minutes and the app returns to the login screen on the next 401. Log in again.

**Optimization jobs stay `queued`** — the RQ worker died inside the container.
`docker logs samanvay` and look for output after `[start] launching RQ worker...`.

**The browser says `DNS_PROBE_POSSIBLE` / "DNS address could not be found" for a
`trycloudflare.com` link** — the hostname was loaded before Cloudflare's DNS started
answering for it, and the browser cached the failure. Reload the tab; if it sticks,
clear the browser's host cache (`brave://net-internals/#dns` →
*Clear host cache*, same path on Chrome/Edge).

**A previously working `trycloudflare.com` link is suddenly `NXDOMAIN`** — that
hostname belonged to a tunnel that has since exited. Quick Tunnel names are assigned
per process: restart `deploy/serve.sh` and you get a new one. `docker logs
samanvay-tunnel` shows the hostname the *running* tunnel owns.

**Ctrl-C killed the tunnel but the app is still up** — by design; the container is
detached. Reopen a tunnel without rebuilding (`bash deploy/serve.sh --no-build`), or
stop everything:

```bash
docker rm -f samanvay-tunnel samanvay
```

---

## Running it locally

`START-SAMANVAY.bat` (double-click, Windows) runs the **working tree** — no image
build, so a UI fix is visible on reload instead of needing a rebuild. It starts Redis
in Docker, the API on `:8000`, the RQ worker, and Vite on `:5173`, verifies the
`/api` proxy, opens the dashboard, and shuts all four down on a keypress.

Use `http://localhost:5173`, not `http://127.0.0.1:5173` — Vite binds IPv6 first, so
the `127.0.0.1` form is refused. There is no public link on this path.

It runs on SQLite (`demo.db` at the repo root). For the full stack on
Postgres + PostGIS, from `infra/`:

```bash
docker compose --env-file ../.env up --build
```

That brings up Postgres + PostGIS, Redis, the API on `:8000` and the worker; then
`npm run dev --prefix frontend` serves the SPA on `:5173` with its own `/api` proxy.

