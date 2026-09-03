#!/usr/bin/env bash
# Single-container process supervisor for SAMANVAY.
# Boots the four processes we run separately in development — Redis, the RQ
# worker, the FastAPI API, and Nginx — inside one container, then hands the
# foreground to Nginx so the container stays alive. One image, one port: the
# whole app (SPA + API) is reachable through http://localhost:7860, which is
# what `cloudflared tunnel --url` publishes.
set -euo pipefail

APP_DIR=/home/user/app
cd "$APP_DIR"

# --- Defaults (override with `docker run -e ...`) ---------------------------
# The DB lives in /tmp, not in $APP_DIR: WORKDIR creates /home/user/app as root,
# so the non-root runtime user cannot create a new file there and SQLite fails
# with "unable to open database file". /tmp is world-writable.
export DATABASE_URL="${DATABASE_URL:-sqlite:////tmp/demo.db}"
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
export APP_ENV="${APP_ENV:-production}"
export PYTHONUNBUFFERED=1

# --- Redis (in-memory only; the demo DB is reseeded every boot) -------------
echo "[start] launching redis..."
redis-server --port 6379 --dir /tmp --save "" --appendonly no --pidfile /tmp/redis.pid &
until redis-cli -p 6379 ping >/dev/null 2>&1; do sleep 0.3; done
echo "[start] redis is up."

# --- Seed the ephemeral database --------------------------------------------
# Nothing is persisted outside the container, so every cold start rebuilds the
# synthetic demo dataset (drop_all + create_all + seed), including the demo
# users needed to log in. Deterministic: random.seed(26027).
echo "[start] seeding synthetic demo data..."
python -m data.generate_synthetic_data

# --- Background worker (optimization + simulation queues) -------------------
echo "[start] launching RQ worker..."
python -m app.worker &

# --- FastAPI (internal only; Nginx is the public face) ----------------------
echo "[start] launching API..."
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
until curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; do sleep 0.5; done
echo "[start] API is healthy."

# --- Nginx in the foreground ------------------------------------------------
echo "[start] launching nginx on :7860 ..."
exec nginx -c /home/user/app/nginx.conf -g 'daemon off;'
