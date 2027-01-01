from __future__ import annotations

import queue
import threading
import time

from randpic.core.tasks import Priority, WorkerPool


def test_visible_work_never_waits_for_prefetching():
    results: queue.Queue = queue.Queue()
    pool = WorkerPool("test", 3, lambda call: call(), prefetch_limit=2)
    release = threading.Event()
    for _ in range(6):
        pool.submit(lambda _: release.wait(5), priority=Priority.PREFETCH)
    pool.submit(lambda _: "shown", results.put, priority=Priority.VISIBLE)
    assert results.get(timeout=1) == "shown"
    release.set()
    assert pool.drain(2)
    pool.close()


def test_order_and_reprioritising():
    done: list[int] = []
    pool = WorkerPool("test", 1, lambda call: call())
    gate = threading.Event()
    pool.submit(lambda _: gate.wait(5))
    time.sleep(0.05)
    jobs = [
        pool.submit(lambda _, n=n: n, done.append, priority=Priority.PREFETCH, order=n)
        for n in range(4)
    ]
    pool.reprioritise(jobs[3], Priority.VISIBLE, 0)
    jobs[1].cancel()
    gate.set()
    assert pool.drain(2)
    assert done == [3, 0, 2]
    pool.close()


def test_cancelling_a_finished_job_still_stops_its_callback():
    calls: list = []
    pool = WorkerPool("test", 1, calls.append)
    job = pool.submit(lambda _: 1, lambda _: (_ for _ in ()).throw(AssertionError))
    assert pool.drain(2)
    job.cancel()
    calls[0]()
    pool.close()
