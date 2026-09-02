# Deploying SAMANVAY to Hugging Face Spaces (free)

This repo ships as a **single Docker image** that runs the whole stack — the
React frontend, the FastAPI API, the Redis-backed job worker, and an Nginx
reverse proxy — on one public port. Hugging Face **Spaces** runs that image for
free (CPU basic tier), gives you HTTPS out of the box, and needs no credit card.

**What a visitor gets:** a public URL (e.g. `https://<user>-samanvay.hf.space`)
serving the full app. Log in with the demo accounts below.

---

## How it works (so nothing surprises you)

- **Database:** SQLite, seeded on every boot. The only PostGIS-specific query in
  the code is guarded by `if IS_SQLITE`, so no Postgres server is needed.
- **Data resets on restart.** Spaces storage is ephemeral, so each cold start
  re-runs the deterministic synthetic seeder (`random.seed(26027)`) — the demo
  data is always the same. Anything created during a session is wiped when the
  Space restarts or sleeps.
- **Sleeps when idle.** Free Spaces pause after ~48h idle and cold-start on the
  next visit (first load takes ~30–60s while the container boots and seeds).
- **One port.** Nginx listens on `7860` (the value in the README frontmatter),
  serves the built SPA, and proxies `/api/*` to the API — stripping the `/api`
  prefix exactly like the Vite dev proxy did.

---

## Prerequisites

1. A free Hugging Face account — sign up at https://huggingface.co/join
2. A Hugging Face **access token** with **write** permission:
   Settings → Access Tokens → *New token* → role **Write** → copy it.
   (You'll paste this as the password when git pushes to the Space.)

---

## Deploy (git push — recommended)

### 1. Create the Space
Go to https://huggingface.co/new-space and set:
- **Owner:** your username
- **Space name:** `samanvay` (or anything)
- **SDK:** **Docker** → **Blank** template
- **Visibility:** **Public**

Click *Create Space*. It opens an almost-empty git repo.

### 2. (Recommended) Set the JWT secret
In the Space: **Settings → Variables and secrets → New secret**
- **Name:** `JWT_SECRET_KEY`
- **Value:** a long random string, e.g. generate one with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Without this the app still boots, but it signs login tokens with a known
insecure default — fine for a throwaway demo, not for anything public you care
about.

### 3. Push this repo to the Space
From the repo root (`C:\AKV\PS26027`), add the Space as a second remote and push.
Replace `<user>` with your HF username:

```bash
git remote add space https://huggingface.co/spaces/<user>/samanvay
```

```bash
git push --force space main
```

When prompted: **username** = your HF username, **password** = the write token
from the prerequisites. (`--force` is safe here — the Space starts empty and
this makes its first real commit.)

### 4. Watch it build
Open the Space page and click the **Logs / Building** tab. The first build takes
~5–10 min (it installs Python deps and builds the frontend). When it flips to
**Running**, click **App** — your public URL is live.

---

## Demo logins

| Username | Password | Role | Notes |
|---|---|---|---|
| `planner1` | `Demo@12345` | Planner | best starting view |
| `engineer1` | `Demo@12345` | Engineer | |
| `controller1` | `Demo@12345` | Controller | |
| `approver1` | `Demo@12345` | Approver | **MFA on** — TOTP secret `JBSWY3DPEHPK3PXP` |
| `auditor1` | `Demo@12345` | Auditor | audit log + verify |

For the MFA account, add the secret `JBSWY3DPEHPK3PXP` to any authenticator app
(Google Authenticator, Authy, …) to get the 6-digit code.

---

## Updating the deployed app

Push again — Spaces rebuilds automatically on every push:

```bash
git push space main
```

(After the first `--force`, plain pushes work as the histories now share a base.)

---

## Security notes (before showing this to anyone who matters)

These are **demo-only** values baked into the synthetic seeder — rotate them for
any real pilot:
- `Demo@12345` (all seeded users) and the TOTP secret `JBSWY3DPEHPK3PXP`.
- The MFA QR-setup screen sends the provisioning URI (which contains the TOTP
  secret) to the third-party image service `api.qrserver.com`.
- Always set your own `JWT_SECRET_KEY` (step 2) for a public deployment.

The real `.env` is gitignored and never leaves your machine — only `.env.example`
(placeholders) is in the repo.
