"""
Test-session bootstrap. Two things every test module in here needs, done once
and done first (pytest imports conftest.py before any test module):

1. Force an in-memory SQLite DATABASE_URL. `app.config` builds its Settings once
   at import time and `app.database` builds the engine from it, so whichever test
   module happened to import `app.*` first used to decide the DB for the entire
   process — and with the real .env that meant a psycopg2 engine, which failed to
   collect on any host without psycopg2 installed. Every module in this suite is
   designed to run DB-free (unit) or on SQLite (the two HTTP modules force it
   themselves), so pinning it here just makes that intent unconditional.
   Also flips models.IS_SQLITE, which swaps the PostGIS geometry column to Text.

2. Put the repo root and `backend/` on sys.path, so `app.*` and the top-level
   `optimization` / `simulation` packages both import no matter which directory
   pytest was invoked from.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
if "sqlite" not in os.environ["DATABASE_URL"].lower():
    os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"

_BACKEND = Path(__file__).resolve().parents[1]
_ROOT = _BACKEND.parent
for _p in (_ROOT, _BACKEND):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
