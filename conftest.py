"""
Repo-root pytest bootstrap.

The test suite spans two import roots that live in different folders:
  * ``app.*``          -> backend/            (Member 1's FastAPI/SQLAlchemy code)
  * ``optimization.*`` -> repo root           (Member 2's solver/bundling/traffic)

Putting both on sys.path here lets ``pytest`` run from the repo root and import
either package without a package install or PYTHONPATH gymnastics — matching the
Docker image, where WORKDIR /app has both roots on the path.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.join(_ROOT, "backend")

for _p in (_ROOT, _BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)
