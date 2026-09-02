# Deploying SAMANVAY (Render + Upstash + Vercel)

This guide deploys SAMANVAY across three free services:
- **Render** → Backend API + background worker (Python/FastAPI)
- **Upstash** → Redis queue (free tier: 10k commands/day)
- **Vercel** → Frontend SPA (React)

All three are free with no credit card required (though Upstash will ask for one for verification but won't charge).

---

## Prerequisites

Three free accounts:
1. **GitHub** (you already have this — your code is pushed)
2. **Render** → https://render.com/signup
3. **Upstash** → https://upstash.com/signup
4. **Vercel** → https://vercel.com/signup

---

## Step 1: Set up Redis (Upstash)

### 1.1 Create database
1. Go to https://upstash.com/signup and create an account
2. Dashboard → **Create Database**
3. Settings:
   - **Name:** samanvay-redis
   - **Type:** Regional
   - **Region:** Pick one close to you (e.g., us-east-1)
   - **Plan:** Free (10k commands/day)
4. Click **Create**

### 1.2 Get connection URL
1. Click on your new database
2. Scroll to **REST API** section
3. Copy the **UPSTASH_REDIS_REST_URL** — it looks like:
   ```
   redis://default:XXXXXX@us1-XXXXX.upstash.io:6379
   ```
4. **Save this** — you'll paste it into Render in Step 2

---

## Step 2: Deploy Backend (Render)

### 2.1 Create services from Blueprint
1. Go to https://dashboard.render.com
2. Click **New +** → **Blueprint**
3. **Connect your GitHub repo** (search for `PS26027` or your repo name)
4. Render detects `render.yaml` and shows:
   - `samanvay-api` (Web Service)
   - `samanvay-worker` (Background Worker)
5. Click **Apply**

Render will start building both services. This takes ~5-7 minutes.

### 2.2 Add secrets (CRITICAL — do this before the build finishes)
While the build runs:

#### For `samanvay-api`:
1. Dashboard → **samanvay-api** → **Environment**
2. Click **Add Environment Variable** twice and add:

   **Variable 1:**
   - Key: `REDIS_URL`
   - Value: *paste the Upstash URL from Step 1.2*

   **Variable 2:**
   - Key: `JWT_SECRET_KEY`
   - Value: Generate a random secret. Run this locally:
     ```bash
     python -c "import secrets; print(secrets.token_urlsafe(48))"
     ```
     Copy the output and paste it here.

3. Click **Save Changes**

#### For `samanvay-worker`:
1. Dashboard → **samanvay-worker** → **Environment**
2. Add the **same two variables** (REDIS_URL and JWT_SECRET_KEY with identical values)
3. Click **Save Changes**

Both services will auto-restart with the new variables.

### 2.3 Get your API URL
1. Once `samanvay-api` shows **Live** (green dot):
2. Click on it → copy the URL at the top (e.g., `https://samanvay-api.onrender.com`)
3. **Test it:** Open `https://samanvay-api.onrender.com/health` in your browser
   - Should return: `{"status":"ok","env":"production"}`
4. **Save this URL** — you'll use it in Step 3

---

## Step 3: Deploy Frontend (Vercel)

### 3.1 Import project
1. Go to https://vercel.com/new
2. Click **Import Git Repository**
3. Connect your GitHub account and select your `PS26027` repo
4. Vercel auto-detects it as a Vite app

### 3.2 Configure build
1. **Framework Preset:** Vite
2. **Root Directory:** Leave as `.` (Vercel will use the `vercel.json` config)
3. **Build Command:** (auto-filled from vercel.json)
4. **Output Directory:** `frontend/dist`
5. Click **Environment Variables** and add:
   - Key: `VITE_API_BASE_URL`
   - Value: Your Render API URL from Step 2.3 (e.g., `https://samanvay-api.onrender.com`)
     **Important:** No trailing slash, no `/api` suffix
6. Click **Deploy**

Build takes ~2-3 minutes.

### 3.3 Get your frontend URL
Once deployed:
- Vercel shows your URL: `https://samanvay.vercel.app` (or similar)
- **Save this** — you need to update CORS in Step 4

---

## Step 4: Update CORS (Backend)

Now that you have your Vercel URL, tell the backend to allow requests from it:

### 4.1 Update render.yaml locally
Open `render.yaml` and find the `CORS_ORIGINS` line (around line 29):

```yaml
- key: CORS_ORIGINS
  value: https://samanvay.vercel.app,https://samanvay-git-main-akvanugrah.vercel.app,https://samanvay-akvanugrah.vercel.app
```

Replace with **your actual Vercel domains**:
- Main domain: e.g., `https://samanvay-akvanugrah.vercel.app`
- Preview domains: Vercel generates `*-git-<branch>-<user>.vercel.app` for each branch
- List all variants separated by commas, no spaces

### 4.2 Push and redeploy
```bash
git add render.yaml
git commit -m "Update CORS origins for Vercel"
git push origin main
```

Render auto-detects the change and redeploys `samanvay-api` (~2 min).

---

## Step 5: Test the deployment

1. Open your Vercel URL: `https://samanvay-akvanugrah.vercel.app`
2. You should see the login page
3. Log in with:
   - Username: `planner1`
   - Password: `Demo@12345`
4. Try running an optimization (Dashboard → Optimize)
5. Check the worker is processing jobs:
   - Render Dashboard → `samanvay-worker` → **Logs**
   - You should see `[start] launching RQ worker...` and job processing logs

---

## Demo Accounts

| Username | Password | Role | Notes |
|---|---|---|---|
| `planner1` | `Demo@12345` | Planner | Best starting view |
| `engineer1` | `Demo@12345` | Engineer | |
| `controller1` | `Demo@12345` | Controller | |
| `approver1` | `Demo@12345` | Approver | **MFA enabled** — TOTP secret `JBSWY3DPEHPK3PXP` |
| `auditor1` | `Demo@12345` | Auditor | Audit log + verify |

---

## Important Notes

### Cold starts (Render free tier)
- The API **sleeps after 15 minutes of inactivity**
- First request after sleep takes ~60-90 seconds to wake up
- Subsequent requests are instant
- **Workaround:** Use a free uptime monitor (e.g., UptimeRobot) to ping `/health` every 10 minutes

### Data persistence
- **Database resets on every Render restart** (SQLite in `/tmp` is ephemeral)
- The synthetic seeder runs on boot, so demo data is always fresh
- For real data persistence, you'd need to:
  - Switch to a managed Postgres database, or
  - Use Render's persistent disk (paid feature)

### Security
- **Rotate demo credentials** before any real pilot:
  - `Demo@12345` password
  - TOTP secret `JBSWY3DPEHPK3PXP`
  - Set a strong `JWT_SECRET_KEY`
- The MFA QR setup sends the TOTP secret to `api.qrserver.com` (third-party)

### Costs
- **Render free tier:** 750 hours/month (enough for 1 service running 24/7, or 2 services at 50% uptime)
- **Upstash free tier:** 10k Redis commands/day (plenty for demos)
- **Vercel free tier:** 100 GB bandwidth/month
- **Total: $0/month** for light demo use

If you exceed limits:
- Render: services pause until next month
- Upstash: commands throttled
- Vercel: builds pause (site stays up)

---

## Troubleshooting

### "Network Error" or "Failed to fetch" in frontend
- Check CORS: did you update `render.yaml` with your Vercel domain?
- Check API is awake: open `https://your-api.onrender.com/health`
- Check browser console for CORS errors

### Jobs stuck in "queued" state
- Worker might be asleep or crashed
- Render Dashboard → `samanvay-worker` → check **Logs** and **Events**
- Restart worker: Dashboard → **Manual Deploy** → **Clear build cache & deploy**

### "unable to open database file"
- SQLite path is `/tmp/demo.db` (ephemeral but writable)
- This is expected on Render free tier
- DB is reseeded on every boot

---

## Next Steps

Once deployed:
1. Share your Vercel URL with your team/judges
2. Monitor usage in each dashboard (Render/Upstash/Vercel)
3. For production: switch to Postgres, add persistent disk, upgrade tiers
