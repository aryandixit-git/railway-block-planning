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

if __name__ == "__main__":
    worker = WorkerClass([optimization_queue, simulation_queue], connection=redis_conn)
    worker.work(with_scheduler=True)
