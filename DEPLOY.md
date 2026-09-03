# Deploying SAMANVAY (Cloudflare Quick Tunnel)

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

- **Docker Desktop**. `START-SAMANVAY.bat` will start it for you if it isn't up yet.
- `cloudflared` is optional. If it isn't on your `PATH`, the `cloudflare/cloudflared`
  Docker image is used instead — nothing to install.

---

## Quick start — Windows (double-click)

Double-click **`START-SAMANVAY.bat`** in the repo root. It starts Docker Desktop if
it isn't running, builds the image, waits for the API to report healthy, opens the
tunnel, then prints the public link, copies it to your clipboard, and opens it in
your browser:

```
==============================================================
  SAMANVAY - starting the app and opening a public link
==============================================================
[1/4] Docker is ready.
[2/4] Building the image (the FIRST run takes several minutes)...
[3/4] Starting the app on http://localhost:7860
      seeding the demo database.... ok
[4/4] Opening the Cloudflare tunnel...
==============================================================
  PUBLIC LINK   https://intimate-montgomery-trinity-karl.trycloudflare.com
  LOGIN         planner1  /  Demo@12345
==============================================================
```

Press any key in that window to shut the app and the link down — it removes both
containers for you. Leave the window open for as long as you want the link alive.

The `.bat` needs nothing but Docker Desktop: `cloudflared` runs as a container, and
the URL is scraped out of `docker logs` with the PowerShell that ships with Windows.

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

Seeded on every container start by `data/generate_synthetic_data.py`
(`random.seed(26027)`, so the dataset is identical every run).

---

## How the container is wired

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

A Quick Tunnel URL is **public and unauthenticated at the edge** — anyone with the
link reaches the login page. That's fine for a demo with seeded data, but:

- Don't leave a tunnel open longer than the demo. The URL is unguessable but not
  private, and Cloudflare terminates TLS.
- Rotate `Demo@12345` and the TOTP secret `JBSWY3DPEHPK3PXP` before any real pilot;
  both are public in this repo.
- `JWT_SECRET_KEY` falls back to the insecure development default
  (`backend/app/config.py`). For anything beyond a demo, pass a real one:
  ```bash
  docker run -d --name samanvay -p 7860:7860 -e JWT_SECRET_KEY="$(python -c 'import secrets;print(secrets.token_urlsafe(48))')" samanvay:local
  ```
- The in-app MFA QR setup builds its image via the third-party `api.qrserver.com`,
  so the provisioning URI (containing the TOTP secret) leaves your machine.
- The SPA keeps its 15-minute access token in `sessionStorage`
  (`frontend/src/lib/api.ts`) — a deliberate demo tradeoff; production wants an
  httpOnly refresh cookie.

---

## Troubleshooting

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
*Clear host cache*, same path on Chrome/Edge). `START-SAMANVAY.bat` polls the link
until it answers before opening your browser, so it should not hit this.

**A previously working `trycloudflare.com` link is suddenly `NXDOMAIN`** — that
hostname belonged to a tunnel that has since exited. Quick Tunnel names are assigned
per process: restart the launcher and you get a new one. `docker logs
samanvay-tunnel` shows the hostname the *running* tunnel owns.

**You closed the `.bat` window with the X instead of a keypress** — the containers
are detached, so the app and the link are still up. Stop them with:

```bash
docker rm -f samanvay-tunnel samanvay
```

**`START-SAMANVAY.bat` says `No tunnel URL appeared`** — the tunnel container
started but never reported a hostname within 90 s. It prints the tunnel log right
below that line; a network/proxy block on `trycloudflare.com` is the usual cause.
The app itself is fine on `http://localhost:7860`.

---

## Local development (no container)

Unchanged and unaffected by any of the above:

```bash
docker compose --env-file ../.env up --build
```

from `infra/` brings up Postgres + PostGIS, Redis, the API on `:8000` and the
worker; then `npm run dev --prefix frontend` serves the SPA on `:5173` with its own
`/api` proxy.


