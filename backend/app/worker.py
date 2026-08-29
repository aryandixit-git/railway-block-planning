"""
RQ worker entrypoint (Phase 6).  Run:  python -m app.worker
Listens on both queues and executes the enqueued job functions in
app.jobs (which call into Member 2's optimizer / Member 3's simulation).
"""
from rq import Worker

from app.queue import optimization_queue, redis_conn, simulation_queue

if __name__ == "__main__":
    worker = Worker([optimization_queue, simulation_queue], connection=redis_conn)
    worker.work(with_scheduler=True)
