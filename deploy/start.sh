#!/usr/bin/env bash
# Single-container process supervisor for Hugging Face Spaces.
# Boots the four processes we ran separately in development — Redis, the RQ
# worker, the FastAPI API, and Nginx — inside one container, then hands the
# foreground to Nginx so the Space stays alive.
set -euo pipefail

APP_DIR=/home/user/app
cd "$APP_DIR"

# --- Defaults (overridable via Space secrets / variables) -------------------
export DATABASE_URL="${DATABASE_URL:-sqlite:////home/user/app/demo.db}"
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
export APP_ENV="${APP_ENV:-production}"
export PYTHONUNBUFFERED=1

# --- Redis (in-memory only; the demo DB is reseeded every boot) -------------
echo "[start] launching redis..."
redis-server --port 6379 --dir /tmp --save "" --appendonly no --pidfile /tmp/redis.pid &
until redis-cli -p 6379 ping >/dev/null 2>&1; do sleep 0.3; done
echo "[start] redis is up."

# --- Seed the ephemeral database --------------------------------------------
# Spaces disks reset on restart, so every cold start rebuilds the synthetic
# demo dataset (drop_all + create_all + seed). Deterministic: random.seed(26027).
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
