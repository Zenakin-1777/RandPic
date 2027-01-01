"""Running blocking work away from the interface thread, in priority order.

Callbacks always arrive through the ``dispatch`` function given to the pool, which the app
connects to the interface thread. A cancelled job never calls back.
"""

from __future__ import annotations

import enum
import itertools
import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

from randpic.core.errors import Cancelled

log = logging.getLogger(__name__)

Dispatch = Callable[[Callable[[], None]], None]


class Priority(enum.IntEnum):
    VISIBLE = 0  # the user is looking at an empty space until this finishes
    NORMAL = 1
    PREFETCH = 2


class Timer(Protocol):
    def cancel(self) -> None: ...


class Scheduler(Protocol):
    """Delayed calls on the interface thread."""

    def call_later(self, milliseconds: int, callback: Callable[[], None]) -> Timer: ...


class Job:
    """Handle for submitted work. Use from the interface thread."""

    def __init__(
        self,
        work: Callable[[threading.Event], Any],
        on_done: Callable[[Any], None] | None,
        on_error: Callable[[Exception], None] | None,
        priority: Priority,
        order: int,
        sequence: int,
    ) -> None:
        self.work = work
        self.on_done = on_done
        self.on_error = on_error
        self.priority = priority
        self.order = order
        self.sequence = sequence
        self.cancelled = threading.Event()

    def cancel(self) -> None:
        self.cancelled.set()

    @property
    def rank(self) -> tuple[int, int, int]:
        return (self.priority, self.order, self.sequence)


class TaskRunner(Protocol):
    def submit(
        self,
        work: Callable[[threading.Event], Any],
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        *,
        priority: Priority = Priority.NORMAL,
        order: int = 0,
    ) -> Job: ...


class WorkerPool:
    """A fixed set of threads that always takes the most urgent waiting job.

    ``prefetch_limit`` caps how many threads prefetching may occupy, so an image the user is
    waiting for always finds a free one.
    """

    def __init__(
        self, name: str, workers: int, dispatch: Dispatch, prefetch_limit: int | None = None
    ) -> None:
        self._dispatch = dispatch
        self._prefetch_limit = workers if prefetch_limit is None else prefetch_limit
        self._changed = threading.Condition()
        self._waiting: list[Job] = []
        self._running: set[Job] = set()
        self._sequence = itertools.count()
        self._closed = False
        for index in range(workers):
            threading.Thread(target=self._loop, name=f"{name}-{index}", daemon=True).start()

    def submit(
        self,
        work: Callable[[threading.Event], Any],
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        *,
        priority: Priority = Priority.NORMAL,
        order: int = 0,
    ) -> Job:
        job = Job(work, on_done, on_error, priority, order, next(self._sequence))
        with self._changed:
            if self._closed:
                job.cancel()
                return job
            self._waiting.append(job)
            self._changed.notify()
        return job

    def reprioritise(self, job: Job, priority: Priority, order: int) -> None:
        with self._changed:
            job.priority, job.order = priority, order
            self._changed.notify()

    def drain(self, timeout: float) -> bool:
        """Wait until no work is left. Returns False if ``timeout`` seconds were not enough."""
        with self._changed:
            return self._changed.wait_for(
                lambda: not self._running and all(j.cancelled.is_set() for j in self._waiting),
                timeout,
            )

    def close(self) -> None:
        with self._changed:
            self._closed = True
            for job in (*self._waiting, *self._running):
                job.cancel()
            self._waiting.clear()
            self._changed.notify_all()

    def _next_job(self) -> Job | None:
        self._waiting = [job for job in self._waiting if not job.cancelled.is_set()]
        prefetching = sum(job.priority is Priority.PREFETCH for job in self._running)
        allowed = [
            job
            for job in self._waiting
            if job.priority is not Priority.PREFETCH or prefetching < self._prefetch_limit
        ]
        return min(allowed, key=lambda job: job.rank) if allowed else None

    def _loop(self) -> None:
        while True:
            with self._changed:
                while (job := self._next_job()) is None:
                    if self._closed:
                        return
                    self._changed.wait()
                self._waiting.remove(job)
                self._running.add(job)
            self._run(job)
            with self._changed:
                self._running.discard(job)
                self._changed.notify_all()

    def _run(self, job: Job) -> None:
        try:
            result = job.work(job.cancelled)
        except Cancelled:
            return
        except Exception as error:
            if job.on_error is None:
                log.debug("background task failed: %s", error)
                return
            self._deliver(job, job.on_error, error)
        else:
            if job.on_done is not None:
                self._deliver(job, job.on_done, result)

    def _deliver(self, job: Job, callback: Callable[[Any], None], value: Any) -> None:
        def call() -> None:
            if not job.cancelled.is_set():
                callback(value)

        self._dispatch(call)
