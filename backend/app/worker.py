"""
RQ worker entrypoint (Phase 6).  Run:  python -m app.worker
Listens on both queues and executes the enqueued job functions in
app.jobs (which call into Member 2's optimizer / Member 3's simulation).
"""
import os

from rq import SimpleWorker, Worker

from app.queue import optimization_queue, redis_conn, simulation_queue

# RQ's default Worker forks a work-horse per job, which gives each solve its own
# process (a hung solve can be killed without taking the worker down). os.fork
# only exists on POSIX, so on Windows dev machines fall back to SimpleWorker,
# which runs the job in-process. Docker/Linux — the deployment target — keeps the
# forking worker.
WorkerClass = Worker if hasattr(os, "fork") else SimpleWorker

# The scheduler thread exists to run enqueue_in / enqueue_at jobs, and it polls
# Redis roughly once a second to find them. Nothing in this app enqueues a delayed
# job, so on a local Redis it is free but pointless, and on a metered hosted Redis
# (Upstash free: 500K commands/month) that poll alone is ~2.6M commands a month —
# it would exhaust the plan on its own. Off by default; set RQ_WITH_SCHEDULER=1
# if a delayed job is ever added.
WITH_SCHEDULER = os.getenv("RQ_WITH_SCHEDULER", "0") == "1"

if __name__ == "__main__":
    worker = WorkerClass([optimization_queue, simulation_queue], connection=redis_conn)
    worker.work(with_scheduler=WITH_SCHEDULER)
