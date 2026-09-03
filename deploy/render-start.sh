#!/usr/bin/env bash
# Render START step — one free web service running BOTH processes:
#
#   app.worker   RQ worker, queues: optimization, simulation
#   uvicorn      the API, on Render's $PORT
#
# Render's free plan has no `type: worker`, so they share this container. That is
# also why DATABASE_URL defaults to a file here: two containers would mean two
# filesystems, and the worker would write results the API could never read.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# optimization/, simulation/ and data/ sit at the repo root; the API's imports are
# rooted at backend/. Both must be importable.
export PYTHONPATH="$ROOT:$ROOT/backend"
export DATABASE_URL="${DATABASE_URL:-sqlite:///$ROOT/demo.db}"

# Without this every enqueue silently targets the localhost default in
# backend/app/config.py, so the API accepts solves that no worker ever sees.
if [ -z "${REDIS_URL:-}" ]; then
  echo "[start] FATAL: REDIS_URL is not set."
  echo "[start] Upstash console -> your database -> Connect -> copy the rediss:// URL,"
  echo "[start] then paste it into the samanvay service's environment on Render."
  exit 1
fi

# Normally a no-op: render-build.sh already seeded this file into the artifact.
# It matters when DATABASE_URL was moved to a Render disk, or a build predates
# the seeding step — better a slow first boot than an empty dashboard.
DB_FILE="${DATABASE_URL#sqlite:///}"
case "$DATABASE_URL" in
  sqlite*)
    if [ ! -s "$DB_FILE" ]; then
      echo "[start] no database at $DB_FILE — seeding (about a minute)"
      python -m data.generate_synthetic_data || { echo "[start] seeding failed"; exit 1; }
    fi
    ;;
esac

echo "[start] launching RQ worker"
python -m app.worker &
WORKER_PID=$!

# --proxy-headers with --forwarded-allow-ips keeps slowapi's get_remote_address
# reading X-Forwarded-For instead of Render's proxy. Without it every caller
# shares one bucket and the 5/minute limit on /optimization/run is global.
echo "[start] launching uvicorn on ${PORT:-8000}"
uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers \
  --forwarded-allow-ips="*" &
API_PID=$!

# Exit as soon as EITHER dies. An API whose worker is dead is the worst failure
# mode this app has: /health passes, solves are accepted, and every run sits at
# "queued" forever. Exiting non-zero makes Render restart the whole thing.
# Bare `wait -n` (no PID arguments) — passing IDs to -n needs bash 5.1, and these
# two are the only children anyway.
wait -n
echo "[start] a process exited — shutting the other down so Render restarts us"
kill "$WORKER_PID" "$API_PID" 2>/dev/null
wait 2>/dev/null
exit 1
