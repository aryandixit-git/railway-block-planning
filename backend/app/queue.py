"""
Redis connection + RQ queue (Phase 6 async job infrastructure — Member 1).

Compute-heavy solves/sims are enqueued here and run in the `worker` process,
so POST endpoints return immediately (no blocking, no DoS via a hung solve).
"""
import redis
from rq import Queue

from app.config import settings

redis_conn = redis.from_url(settings.REDIS_URL)

# Two named queues so a long monthly solve can't starve a quick sim.
optimization_queue = Queue("optimization", connection=redis_conn, default_timeout=600)
simulation_queue = Queue("simulation", connection=redis_conn, default_timeout=300)
