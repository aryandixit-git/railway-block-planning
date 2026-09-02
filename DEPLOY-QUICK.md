# Quick Deploy Checklist

This is a quick reference for the 3-service deployment. Full guide: [DEPLOY.md](DEPLOY.md)

## 1. Upstash (Redis)
- Sign up: https://upstash.com/signup
- Create database → Regional → Free tier
- Copy the `UPSTASH_REDIS_REST_URL` (looks like `redis://default:xxx@xxx.upstash.io:6379`)

## 2. Render (Backend)
- Sign up: https://render.com/signup
- New → Blueprint → Connect your GitHub repo
- Render detects `render.yaml` and creates 2 services:
  - `samanvay-api` (web)
  - `samanvay-worker` (background worker)
- Add environment variables to BOTH services:
  - `REDIS_URL` = your Upstash URL from step 1
  - `JWT_SECRET_KEY` = generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`
- Copy your API URL (e.g., `https://samanvay-api.onrender.com`)

## 3. Vercel (Frontend)
- Sign up: https://vercel.com/signup
- New Project → Import your GitHub repo
- Add environment variable:
  - `VITE_API_BASE_URL` = your Render API URL from step 2 (no trailing slash)
- Deploy

## 4. Update CORS
After Vercel deploys, update `render.yaml` line 29:
```yaml
value: https://your-actual-vercel-domain.vercel.app
```
Commit and push → Render auto-redeploys.

## 5. Test
Open your Vercel URL → Login: `planner1` / `Demo@12345`

---

**Total time:** ~15 minutes  
**Cost:** $0/month (free tiers)

See [DEPLOY.md](DEPLOY.md) for troubleshooting and full details.
