#!/usr/bin/env bash
# Single-container process supervisor for SAMANVAY.
# Boots the four processes we run separately in development — Redis, the RQ
# worker, the FastAPI API, and Nginx — inside one container. One image, one
# port: the whole app (SPA + API) is reachable through http://localhost:7860,
# which is what `cloudflared tunnel --url` publishes under Option 2 and what
# Caddy reverse-proxies under Option 3 (deploy/oracle/docker-compose.yml).
#
# No `-e`: the shutdown path below has to run even when a child exits non-zero.
set -uo pipefail

APP_DIR=/home/user/app
cd "$APP_DIR"

# --- Defaults (override with `docker run -e ...`) ---------------------------
# /tmp, not $APP_DIR: WORKDIR creates /home/user/app as root, so the non-root
# runtime user cannot create a new file there and SQLite fails with "unable to
# open database file". /tmp is world-writable — and, living inside the
# container, empty again on every start, which is why the default behaviour is
# a freshly seeded demo dataset. Point DATABASE_URL at /data (a mounted volume,
# owned by UID 1000 in the image) to keep the database across restarts instead.
export DATABASE_URL="${DATABASE_URL:-sqlite:////tmp/demo.db}"
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
export APP_ENV="${APP_ENV:-production}"
export PYTHONUNBUFFERED=1

# --- Redis (in-memory only: --save "" --appendonly no) ----------------------
# The queue broker, nothing else. Not persisted even when the database is: a
# job in flight when the container stops is lost, which is the right trade for
# work that is cheap to re-run and meaningless once its result row is gone.
echo "[start] launching redis..."
redis-server --port 6379 --dir /tmp --save "" --appendonly no --pidfile /tmp/redis.pid &
REDIS_PID=$!
until redis-cli -p 6379 ping >/dev/null 2>&1; do sleep 0.3; done
echo "[start] redis is up."

# --- Seed the demo database, but only when there is nothing to lose ---------
# generate_synthetic_data is drop_all + create_all + seed, deterministic under
# random.seed(26027). With the default /tmp path the file is always absent, so
# this runs on every start — exactly what Option 2 wants. With DATABASE_URL on
# a mounted volume it runs on the first boot only, and approvals, audit rows
# and solved plans survive a restart. SAMANVAY_FORCE_RESEED=1 rebuilds anyway,
# which is how you reset a demo you have scribbled on.
NEED_SEED=0
case "$DATABASE_URL" in
  sqlite*)
    DB_FILE="${DATABASE_URL#sqlite:///}"
    if [ "${SAMANVAY_FORCE_RESEED:-0}" = "1" ]; then
      echo "[start] SAMANVAY_FORCE_RESEED=1 — rebuilding $DB_FILE from scratch"
      NEED_SEED=1
    elif [ ! -s "$DB_FILE" ]; then
      echo "[start] no database at $DB_FILE — seeding (about a minute)"
      NEED_SEED=1
    else
      echo "[start] keeping the existing database at $DB_FILE"
    fi
    ;;
  *)
    echo "[start] non-sqlite DATABASE_URL — seeding is a deploy step, skipping"
    ;;
esac

if [ "$NEED_SEED" = "1" ]; then
  python -m data.generate_synthetic_data || { echo "[start] seeding failed"; exit 1; }
fi

# --- Background worker (optimization + simulation queues) -------------------
echo "[start] launching RQ worker..."
python -m app.worker &
WORKER_PID=$!

# --- FastAPI (internal only; Nginx is the public face) ----------------------
# --proxy-headers with --forwarded-allow-ips makes uvicorn read the forwarding
# headers nginx.conf passes through, so slowapi's get_remote_address keys the
# 5/minute limit on /optimization/run per caller instead of seeing 127.0.0.1 for
# every request, and redirects are built with the browser's real scheme.
echo "[start] launching API..."
uvicorn app.main:app --host 127.0.0.1 --port 8000 \
  --proxy-headers --forwarded-allow-ips="*" &
API_PID=$!
for _ in $(seq 1 120); do
  curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break
  # Bail out loudly instead of spinning here forever if uvicorn died on import.
  kill -0 "$API_PID" 2>/dev/null || { echo "[start] uvicorn exited during startup"; exit 1; }
  sleep 0.5
done
echo "[start] API is healthy."

# --- Nginx ------------------------------------------------------------------
echo "[start] launching nginx on :7860 ..."
nginx -c /home/user/app/nginx.conf -g 'daemon off;' &
NGINX_PID=$!

# Exit as soon as ANY of the four dies — Redis included, since the queue going
# away is just as fatal as the worker going away. Nginx used to hold the
# foreground with `exec`, which meant a dead RQ worker left a container that
# still served every page and still accepted solves, and every run then sat at
# "queued" forever, looking like a solver bug. Exiting non-zero instead lets
# `restart: unless-stopped` (or `docker run --restart`) rebuild the whole set.
# Bare `wait -n`, no PID arguments: passing them to -n needs bash 5.1, and
# these four are the only children the script has.
ALL_PIDS="$REDIS_PID $WORKER_PID $API_PID $NGINX_PID"
# shellcheck disable=SC2086
trap 'kill $ALL_PIDS 2>/dev/null' TERM INT
wait -n
echo "[start] a process exited — stopping the others so the container restarts"
# shellcheck disable=SC2086
kill $ALL_PIDS 2>/dev/null
wait 2>/dev/null
exit 1
