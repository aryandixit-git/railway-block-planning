#!/usr/bin/env bash
# Render BUILD step. Runs once per deploy, on a machine with more RAM and no
# request timeout — so everything slow belongs here, not in render-start.sh.
#
#   1. install backend/requirements.txt
#   2. seed the demo SQLite database into the build artifact
#
# Step 2 is the point. Seeding takes about a minute (data/generate_synthetic_data.py
# builds the whole synthetic railway), and a free Render service spins down after
# 15 idle minutes. Seeding at start instead would add that minute to every single
# wake-up, on top of Render's own ~1 min cold start.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# The solver, the simulation and the seeder live OUTSIDE backend/ (optimization/,
# simulation/, data/), while the API's own imports are rooted at backend/. Both
# directories have to be importable or `python -m data.generate_synthetic_data`
# fails on `from app.models import ...`.
export PYTHONPATH="$ROOT:$ROOT/backend"

echo "==> installing backend requirements"
pip install --no-cache-dir -r backend/requirements.txt

# Same default as render-start.sh. Repo root, not /tmp: Render wipes /tmp between
# the build and the run, which would throw away everything seeded below.
export DATABASE_URL="${DATABASE_URL:-sqlite:///$ROOT/demo.db}"

case "$DATABASE_URL" in
  sqlite*)
    # generate_synthetic_data does drop_all() then create_all(). Destructive by
    # design, and harmless here because this file is created fresh in each build.
    echo "==> seeding the demo database ($DATABASE_URL)"
    python -m data.generate_synthetic_data
    echo "==> seeded"
    ;;
  *)
    # A real Postgres is persistent, and re-seeding it on every deploy would drop
    # every plan and approval the demo had produced. Seed it once by hand:
    #   DATABASE_URL=<url> PYTHONPATH=.:backend python -m data.generate_synthetic_data
    # It needs PostGIS — see backend/app/models.py:74 and infra/init-db.sql:9.
    echo "==> DATABASE_URL is not SQLite; skipping the seed (seed it once by hand)"
    ;;
esac
