# Deploying SAMANVAY

Three ways to put this app in front of someone. All of them are free.

| | Option 1 — Render + Upstash + Vercel | Option 2 — Cloudflare Quick Tunnel | Option 3 — Oracle Always Free |
|---|---|---|---|
| **URL** | `<project>.vercel.app`, permanent | `<random>.trycloudflare.com`, new every run | a hostname you pick, permanent |
| **Needs** | 3 free accounts, no card | Docker Desktop, nothing else | 1 Oracle account, card verified |
| **Runs on** | Render + Vercel + Upstash | Your machine, while `deploy/serve.sh` runs | One 2 OCPU / 12 GB Arm instance |
| **Cold start** | ~1 min after 15 idle minutes | None | None |
| **Solve speed** | Shared CPU, spends the whole cap | Full local CPU | A full dedicated OCPU |
| **Writes survive a restart** | No | No | **Yes** |
| **Setup** | ~15 min in three dashboards | One command | ~45 min, mostly waiting on a build |
| **Best for** | A link you can send and forget | Live demos and judging | The permanent home |

**Option 3 is the one to use if the app has to stay up on a fixed URL for
days, or if an approval you record today has to still be there tomorrow** —
Options 1 and 2 both throw runtime writes away. Option 1 asks for no machine
and no card, and is set up entirely from three dashboards: the four files it
needs (`render.yaml`, `deploy/render-build.sh`, `deploy/render-start.sh`,
`vercel.json`) are already in the repo. For no public link at all, just the app
on this machine against the working tree, see
[Running it locally](#running-it-locally).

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

## What runs where (Option 1)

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

## Before you demo on this (Option 1)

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

## How the container is wired (Options 2 and 3)

`Dockerfile` builds the SPA in a `node:20-slim` stage, then copies it into a
`python:3.11-slim` runtime alongside the backend. `deploy/start.sh` boots four
processes and then waits on all of them:

```
redis-server            queue broker, in-memory only (--save "")
generate_synthetic_data schema + seed — only when the database is missing
app.worker              RQ worker, optimization + simulation queues
uvicorn 127.0.0.1:8000  API, internal only, --proxy-headers
nginx :7860             public: / -> SPA, /api/ -> uvicorn
```

`start.sh` exits non-zero the moment **any** of those three long-lived
processes dies, so `--restart` / `restart: unless-stopped` rebuilds the whole
set. Nginx used to hold the foreground instead, which meant a dead RQ worker
left a container that still served every page and still accepted solves — and
every run then sat at `queued` forever, looking exactly like a solver bug.

The seed is conditional on the database file being absent or empty. With the
default `DATABASE_URL=sqlite:////tmp/demo.db` that is true on every start, so
Option 2 always comes up on a freshly seeded dataset. Point `DATABASE_URL` at
`/data` (a mounted volume, which is what Option 3 does) and it seeds once, then
leaves your data alone. `SAMANVAY_FORCE_RESEED=1` rebuilds it deliberately.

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

Every one of the three ways ends up **public and unauthenticated at the edge** —
anyone with the link reaches the login page. Fine for a demo on seeded data, but:

- Don't leave a Quick Tunnel open longer than the demo. The URL is unguessable but
  not private, and Cloudflare terminates TLS.
- Rotate `Demo@12345` and the TOTP secret `JBSWY3DPEHPK3PXP` before any real pilot;
  both are public in this repo.
- `JWT_SECRET_KEY` falls back to the insecure development default in
  `backend/app/config.py`. `render.yaml` sets a generated one
  (`generateValue: true`) and `deploy/oracle/docker-compose.yml` refuses to
  start without one, so this only bites Option 2 — pass a real one there:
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

# Option 3 — Oracle Cloud Always Free (a real VPS)

One Always Free Arm instance runs the whole app in the same container Option 2
uses, with two differences that matter: the database sits on a Docker volume
instead of in `/tmp`, so it survives restarts and reboots, and Caddy terminates
real HTTPS on your own hostname instead of a tunnel handing you a new random
name every run.

| | |
|---|---|
| **Cost** | ₹0 indefinitely — Always Free is not a trial that expires |
| **Instance** | `VM.Standard.A1.Flex`, up to **2 OCPU / 12 GB** Arm, 200 GB block storage, 10 TB egress/month |
| **Cold starts** | None. Nothing spins down |
| **Database** | SQLite on the `samanvay-data` volume — approvals, audit rows and solved plans persist |
| **Solve quality** | A full dedicated OCPU, so the 30 s cap is 30 s of real search |
| **You now own** | OS patching, the firewall, backups, and whatever breaks at 2am |

Three things to know before you start, because all three bite people:

- **Signup wants a credit or debit card** for identity verification, with a
  small temporary authorization (refunded). Always Free resources are not
  charged, but the card check is mandatory and Indian debit cards are refused
  often enough to be worth budgeting a second one for.
- **`Out of host capacity`** on instance creation is normal for free Arm
  shapes. It is a shortage, not your quota — retry, and try each availability
  domain in the region.
- **An idle Always Free instance can be reclaimed.** Oracle's rule is that over
  a 7-day window CPU (95th percentile), network **and** memory are all under
  20%. They are ANDed, so keeping any one of them up protects the instance; on
  a 12 GB box, holding a few GB resident is the easy one.

## 1. Create the instance (10 min)

1. https://signup.oraclecloud.com → sign up. Pick your **home region** with
   care: Always Free resources only exist there and it cannot be changed later.
   Mumbai or Hyderabad for an Indian audience.
2. Console → **Compute** → **Instances** → **Create instance**.
   - **Image**: Canonical Ubuntu 24.04 (22.04 is fine too).
   - **Shape**: **Ampere** → `VM.Standard.A1.Flex` → **2 OCPUs, 12 GB**. It must
     say *Always Free-eligible*. Do not take the AMD `E2.1.Micro` default; 1 GB
     and 1/8 of an OCPU will build this image very slowly.
   - **Networking**: create a new VCN, and leave **Assign a public IPv4
     address** on.
   - **SSH keys**: paste your public key, or let Oracle generate one and
     download it — there is no second chance to download it.
3. Note the **public IP address** once it reports *Running*.

Arm is not a compromise here: `ortools` publishes `manylinux_2_17_aarch64`
wheels for CPython 3.8–3.12, and the image pins 3.11.

## 2. Open 80 and 443 on the VCN (2 min)

**Do not skip this.** It is the most common reason a perfectly configured
instance answers nothing at all, and there is no error message anywhere to tell
you — connections just hang.

Console → **Networking** → **Virtual Cloud Networks** → your VCN → the public
**subnet** → its **security list** → **Add Ingress Rules**, twice:

| Source CIDR | IP protocol | Destination port |
|---|---|---|
| `0.0.0.0/0` | TCP | `80` |
| `0.0.0.0/0` | TCP | `443` |

Leave the existing SSH rule alone.

## 3. Prepare the host (5 min)

```bash
ssh ubuntu@<your-public-ip>
```

```bash
sudo apt-get update && sudo apt-get install -y git && git clone https://github.com/AKVanugrah06/railway-block-planning.git samanvay && cd samanvay && sudo bash deploy/oracle/setup.sh
```

`deploy/oracle/setup.sh` opens 80/443 in the host's own iptables and persists
them, installs Docker Engine and the compose plugin from Docker's apt repo, and
adds a 2 GB swapfile if the instance has none. Then log out and back in, so your
membership of the `docker` group takes effect.

Oracle's Ubuntu images ship an iptables ruleset whose `INPUT` chain ends in a
blanket `REJECT` with an ACCEPT for SSH and little else — the host firewall is a
second gate behind the VCN one, and both have to be open. The script installs
Docker *after* editing those rules on purpose: the daemon inserts its own jumps
at the head of `FORWARD` when it starts, and reloading saved rules afterwards
can push Oracle's `FORWARD` REJECT back above them, which silently breaks all
container networking. If you ever edit iptables again, `sudo systemctl restart
docker` after.

## 4. Configure and start (20 min, almost all of it the build)

```bash
cp deploy/oracle/.env.example deploy/oracle/.env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put that value in `deploy/oracle/.env` as `JWT_SECRET_KEY`. Compose refuses to
start without it rather than letting the API fall back to
`backend/app/config.py`'s `dev-only-insecure-change-me`, which is public in this
repo and would make every token forgeable. Leave `SAMANVAY_SITE_ADDRESS=:80` for
now.

```bash
docker compose -f deploy/oracle/docker-compose.yml up -d --build
```

The first build takes 10–20 minutes: `ortools`, `scipy`, `pandas` and `xgboost`
are large wheels and the SPA compiles in its own stage. Watch it finish, then
watch the app seed itself:

```bash
docker compose -f deploy/oracle/docker-compose.yml logs -f app
```

`[start] no database at /data/demo.db — seeding (about a minute)` then
`[start] API is healthy.` then `[start] launching nginx on :7860`. Now check it
from your own machine:

```bash
curl http://<your-public-ip>/api/health
```

`{"status":"ok","env":"production"}` means every gate is open: VCN, host
firewall, Caddy, the container's Nginx, and uvicorn. Open
`http://<your-public-ip>` and log in with the
[demo accounts](#demo-accounts) — but do not do that over plain HTTP more than
once, because the password crosses the network in clear text. Step 5 fixes that.

## 5. A hostname and real HTTPS (5 min)

Any hostname with an A record pointing at the instance works. Without a domain
of your own, https://www.duckdns.org gives you one free in about a minute.

Point it at the public IP, then:

```bash
sed -i 's/^SAMANVAY_SITE_ADDRESS=.*/SAMANVAY_SITE_ADDRESS=samanvay.duckdns.org/' deploy/oracle/.env
docker compose -f deploy/oracle/docker-compose.yml up -d
```

Caddy fetches a Let's Encrypt certificate on the first request to that name and
renews it forever, and redirects `http://` to `https://`. Set
`SAMANVAY_PUBLIC_URL=https://samanvay.duckdns.org` in the same file too — it is
unused while the SPA and `/api` share one hostname, and wrong the moment they
do not.

## What runs where (Option 3)

```
caddy        :80 :443    the only published ports. TLS, then reverse_proxy app:7860
app          :7860       no published port — reachable only over the compose network
  nginx                    / -> the built SPA,  /api/ -> uvicorn (prefix stripped)
  uvicorn 127.0.0.1:8000   the API
  app.worker               RQ worker: optimization, simulation
  redis-server             the queue, in-memory only
volume samanvay-data     /data/demo.db — the part that survives
volume caddy-data        issued certificates and the ACME account key
```

Only Caddy is exposed. Nothing publishes 8000, 6379 or 5432, so there is no
route to the API or the queue that does not pass through TLS first.

## Operating it

| | |
|---|---|
| Logs | `docker compose -f deploy/oracle/docker-compose.yml logs -f app` |
| Restart | `docker compose -f deploy/oracle/docker-compose.yml restart app` |
| Update to the latest commit | `git pull && docker compose -f deploy/oracle/docker-compose.yml up -d --build` |
| Reset the demo data | `docker compose -f deploy/oracle/docker-compose.yml exec app python -m data.generate_synthetic_data` then `restart app` |
| Back up the database | stop the app, then `docker compose -f deploy/oracle/docker-compose.yml run --rm -T app cat /data/demo.db > demo-$(date +%F).db` |
| Stop everything | `docker compose -f deploy/oracle/docker-compose.yml down` (volumes survive; `down -v` destroys them) |

The `-T` on the backup is not optional — without it Compose allocates a TTY and
mangles the binary stream. Copying the file while the app is writing to it can
also catch SQLite mid-transaction, which is why the app goes down first; a
`run --rm` container mounts the same volume with nothing else touching it.

Take a backup before any demo you care about. One `docker volume rm` and the
approvals are gone — the seeded dataset always comes back, since it is generated
under `random.seed(26027)`, but nothing recorded through the UI does.

## Before you demo on this (Option 3)

- **The wall-clock cap is unchanged but worth more here.**
  `SOLVER_MAX_SECONDS × max(1, horizon_days // 7)` → 30 s weekly, 120 s monthly.
  On Render's shared CPU those seconds buy a feasible plan that never reaches the
  optimality proof; a dedicated OCPU spends them all on the search.
- **Extra OCPUs do not make one solve faster.** `optimization/scheduler.py:100`
  defaults `workers=1` and the production `solve()` path does not override it, so
  CP-SAT runs single-threaded — deliberately, because that plus
  `random_seed = 26027` is what makes a plan reproducible. The second OCPU buys
  concurrency (a simulation while a solve runs) and headroom, not a better plan.
- **Keep the instance busy enough not to look idle.** See the reclamation rule
  above. A demo box that sits untouched for a week is a candidate.
- **Renew nothing, but do patch.** `unattended-upgrades` is enabled on Oracle's
  Ubuntu images by default; a `sudo reboot` after a kernel update is on you, and
  `restart: unless-stopped` brings the whole stack back by itself.

## Troubleshooting (Option 3)

**`curl http://<ip>/api/health` hangs with no error, and SSH works fine** — the
VCN ingress rules for 80/443 are missing. Step 2. This accounts for most of the
time people lose on Oracle, precisely because nothing reports an error: the
packet is dropped before it reaches the instance.

**`Out of host capacity` when creating the instance** — a shortage of free Arm
shapes in that availability domain, not a problem with your account. Try the
other availability domains in the region and retry later.

**Compose exits with `set JWT_SECRET_KEY in deploy/oracle/.env`** — working as
intended. Generate one with
`python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

**The build dies partway through installing the Python wheels** — out of memory.
Confirm swap exists (`swapon --show`); `deploy/oracle/setup.sh` adds 2 GB if
there was none, and it is skipped if you ran the compose command before the
setup script.

**Caddy logs `could not get certificate from issuer`** — Let's Encrypt could not
reach the instance over HTTP-01. Either the A record has not propagated
(`dig +short <hostname>` should return the public IP), or tcp/80 is closed
somewhere: the VCN rule, or the host iptables rule, or both. It retries on its
own once the path opens.

**Everything answers on `:80` but `https://` refuses the connection** —
`SAMANVAY_SITE_ADDRESS` is still `:80`, so Caddy is not listening on 443 at all.
Set the hostname and `up -d` again.

**The app container restarts every couple of minutes** — one of the three
supervised processes is dying and `start.sh` is taking the others down with it,
on purpose. `docker compose -f deploy/oracle/docker-compose.yml logs app` and
read the lines just before `a process exited`.

**Runs stay `queued`** — the RQ worker is not up. The log should show
`*** Listening on optimization, simulation` shortly after
`[start] launching RQ worker`.

**`unable to open database file`** — `/data` is root-owned, so the non-root
runtime user cannot create the file. This happens when the volume was created by
an image built before `/data` existed. Recreate it: stop the stack,
`docker volume rm samanvay_samanvay-data`, `up -d --build`. You lose the
database; the seeded dataset comes back on the next start.

**Login works but every panel says "Not authenticated"** — the access token
expires after 15 minutes and the app returns to the login screen on the next
401. Log in again.

**The instance vanished from the console** — reclaimed as idle, or the account
was never fully verified. See the reclamation rule above.

---

# Running it locally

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

