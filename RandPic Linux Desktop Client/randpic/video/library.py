"""Everything about videos that outlives a single player: starts loaded ahead, and saving."""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable
from typing import Any

from randpic.core.client import ImgServeClient
from randpic.core.remote_file import Head, RemoteFile
from randpic.core.tasks import Dispatch, Job, Priority, WorkerPool

log = logging.getLogger(__name__)

# Enough for the index and the first seconds of most videos, also in 4K.
HEAD_SIZE = 4 * 1024 * 1024
_HEADS_KEPT = 8


class VideoLibrary:
    def __init__(self, client: ImgServeClient, dispatch: Dispatch) -> None:
        self._client = client
        self._pool = WorkerPool("video", 3, dispatch, prefetch_limit=1)
        self._heads: OrderedDict[str, Head] = OrderedDict()
        self._loading: dict[str, Job] = {}
        self._saving: set[Job] = set()
        self.on_ready: Callable[[], None] = lambda: None  # another start was loaded

    # --- playing -------------------------------------------------------------------------

    def ready(self, url: str) -> bool:
        return url in self._heads

    def plan(self, upcoming: Iterable[str]) -> None:
        """Load the start of these videos, most urgent first, and of no others."""
        wanted = list(upcoming)
        for url in [url for url in self._loading if url not in wanted]:
            self._loading.pop(url).cancel()
        for order, url in enumerate(wanted):
            if url in self._heads:
                self._heads.move_to_end(url)
            elif url in self._loading:
                self._pool.reprioritise(self._loading[url], Priority.PREFETCH, order)
            else:
                self._loading[url] = self._load_head(url, order)

    def source(self, url: str) -> Callable[[], RemoteFile]:
        """What a player needs to read a video. May be called more than once, from any thread."""
        head = self._heads.get(url)
        return lambda: RemoteFile(self._client, url, head)

    def forget(self) -> None:
        self.plan(())
        self._heads.clear()

    def _load_head(self, url: str, order: int) -> Job:
        def work(cancelled: threading.Event) -> Head:
            stream = self._client.open_stream(url, 0, HEAD_SIZE)
            data = bytearray()
            try:
                while not cancelled.is_set() and (chunk := stream.read(HEAD_SIZE)):
                    data += chunk
            finally:
                stream.close()
            return Head(bytes(data), stream.total)

        def loaded(head: Head) -> None:
            self._loading.pop(url, None)
            self._heads[url] = head
            while len(self._heads) > _HEADS_KEPT:
                self._heads.popitem(last=False)
            self.on_ready()

        def failed(error: Exception) -> None:
            self._loading.pop(url, None)
            log.info("could not load the start of an upcoming video: %s", error)

        return self._pool.submit(work, loaded, failed, priority=Priority.PREFETCH, order=order)

    # --- saving --------------------------------------------------------------------------

    @property
    def saving(self) -> bool:
        return bool(self._saving)

    def save(
        self,
        work: Callable[[ImgServeClient, threading.Event], Any],
        on_done: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Run a download in the background. It goes on after the slideshow is left."""

        def finish(callback: Callable[[Any], None], value: Any) -> None:
            self._saving.discard(job)
            callback(value)

        job = self._pool.submit(
            lambda cancelled: work(self._client, cancelled),
            lambda result: finish(on_done, result),
            lambda error: finish(on_error, error),
        )
        self._saving.add(job)

    def close(self) -> None:
        self.forget()
        self._saving.clear()
        self._pool.drain(0)
        self._pool.close()
