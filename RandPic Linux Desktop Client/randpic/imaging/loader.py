"""Keeps the current images and the next ones ready.

The slideshow states what it wants with ``plan``; the loader starts what is missing, keeps what
is already under way, and cancels everything that is no longer wanted.
"""

from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage

from randpic.core.client import ImgServeClient
from randpic.core.disk_cache import DiskCache
from randpic.core.tasks import Dispatch, Job, Priority, WorkerPool
from randpic.imaging.decoder import DecodedImage, DecodeSpec, UndecodableImage, decode, halved

log = logging.getLogger(__name__)

# The client allows 16 connections. This leaves some for API calls and videos, and the limit on
# prefetching always leaves some for the image on screen.
_DOWNLOADS = 10
_PREFETCH_DOWNLOADS = 6
_MB = 1024 * 1024


@dataclass
class _Entry:
    """An image being fetched or decoded."""

    spec: DecodeSpec | None  # None: only bring the file to disk
    priority: Priority
    order: int
    job: Job | None = None
    decoding: bool = False


class ImageLoader(QObject):
    ready = pyqtSignal(str)  # url: ``get`` now returns it
    failed = pyqtSignal(str, Exception)  # url, for images in view only

    def __init__(
        self,
        client: ImgServeClient,
        disk: DiskCache,
        dispatch: Dispatch,
        memory_limit: int | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._disk = disk
        self._memory_limit = memory_limit or _default_memory_limit()
        self._memory: OrderedDict[tuple[str, DecodeSpec], DecodedImage] = OrderedDict()
        self._used = 0
        self._entries: dict[str, _Entry] = {}
        self._visible: set[str] = set()
        self._undecodable: set[str] = set()  # not worth preparing again
        self._extra: set[Job] = set()
        self._downloads = WorkerPool("download", _DOWNLOADS, dispatch, _PREFETCH_DOWNLOADS)
        decoders = min(4, max(2, (os.cpu_count() or 2) // 2))
        self._decoders = WorkerPool("decode", decoders, dispatch, decoders - 1)

    # --- wanting images ------------------------------------------------------------------

    def get(self, url: str, spec: DecodeSpec) -> DecodedImage | None:
        found = self._memory.get((url, spec))
        if found is not None:
            self._memory.move_to_end((url, spec))
        return found

    def plan(self, visible: Iterable[str], upcoming: Iterable[str], spec: DecodeSpec) -> None:
        """Want these images from now on, ``upcoming`` in order of urgency, and no others."""
        self._visible = set(visible)
        wanted: dict[str, _Entry] = {
            url: _Entry(spec, Priority.VISIBLE, 0) for url in self._visible
        }
        # Decode only as many ahead as fit in memory; the rest is worth having on disk.
        room = self._memory_limit // spec.expected_memory - len(wanted) - 1
        for order, url in enumerate(upcoming):
            if url in self._undecodable:
                continue
            if order < room:
                wanted.setdefault(url, _Entry(spec, Priority.PREFETCH, order))
            elif self._disk.enabled:
                wanted.setdefault(url, _Entry(None, Priority.PREFETCH, order))

        for url in [url for url in self._entries if url not in wanted]:
            self._drop(url)
        for url, entry in wanted.items():
            self._want(url, entry)

    def pending(self, url: str) -> bool:
        return url in self._entries

    def load_original(
        self,
        url: str,
        on_done: Callable[[bytes], None],
        on_error: Callable[[Exception], None],
    ) -> Job:
        """Fetch the untouched file, for saving or copying."""
        return self._extra_job(self._downloads, lambda c: self._fetch(url, c), on_done, on_error)

    def load_full_size(
        self,
        url: str,
        on_done: Callable[[list[QImage]], None],
        on_error: Callable[[Exception], None],
    ) -> Job:
        """Decode every pixel, for zooming in. Delivers the image and its smaller copies."""

        def work(cancelled: threading.Event) -> list[QImage]:
            return halved(decode(self._fetch(url, cancelled), None).image)

        return self._extra_job(self._downloads, work, on_done, on_error)

    # --- housekeeping --------------------------------------------------------------------

    def forget_decoded(self) -> None:
        """Drop everything held in memory, for example when the app locks."""
        self.plan((), (), DecodeSpec(1, 1))
        self._memory.clear()
        self._used = 0

    def close(self) -> None:
        self.forget_decoded()
        for job in self._extra:
            job.cancel()
        self._downloads.close()
        self._decoders.close()

    # --- internals -----------------------------------------------------------------------

    def _want(self, url: str, wanted: _Entry) -> None:
        if wanted.spec is not None and (url, wanted.spec) in self._memory:
            self._memory.move_to_end((url, wanted.spec))
            self._drop(url)
            return
        entry = self._entries.get(url)
        if entry is None:
            if wanted.spec is None and self._disk.contains(self._key(url)):
                return
            self._entries[url] = wanted
            self._start_download(url, wanted)
            return
        entry.priority, entry.order = wanted.priority, wanted.order
        if entry.decoding and entry.spec != wanted.spec:
            # Too late to change the size; the file itself is on disk or quick to get again.
            self._drop(url)
            self._want(url, wanted)
            return
        entry.spec = wanted.spec
        if entry.job:
            pool = self._decoders if entry.decoding else self._downloads
            pool.reprioritise(entry.job, entry.priority, entry.order)

    def _drop(self, url: str) -> None:
        entry = self._entries.pop(url, None)
        if entry and entry.job:
            entry.job.cancel()

    def _start_download(self, url: str, entry: _Entry) -> None:
        def fetched(data: bytes) -> None:
            if entry.spec is None:
                self._entries.pop(url, None)
            else:
                self._start_decode(url, entry, entry.spec, data)

        entry.job = self._downloads.submit(
            lambda cancelled: self._fetch(url, cancelled),
            fetched,
            lambda error: self._give_up(url, error),
            priority=entry.priority,
            order=entry.order,
        )

    def _start_decode(self, url: str, entry: _Entry, spec: DecodeSpec, data: bytes) -> None:
        def decoded(result: DecodedImage) -> None:
            self._entries.pop(url, None)
            self._remember((url, spec), result)
            self.ready.emit(url)

        entry.decoding = True
        entry.job = self._decoders.submit(
            lambda _: decode(data, spec),
            decoded,
            lambda error: self._give_up(url, error),
            priority=entry.priority,
            order=entry.order,
        )

    def _give_up(self, url: str, error: Exception) -> None:
        self._entries.pop(url, None)
        if isinstance(error, UndecodableImage):
            self._undecodable.add(url)
        if url in self._visible:
            self.failed.emit(url, error)
        else:
            log.info("could not prepare an upcoming image: %s", error)

    def _key(self, url: str) -> str:
        return self._client.address + url

    def _fetch(self, url: str, cancelled: threading.Event) -> bytes:
        """The original file, from disk if possible. Runs on a worker thread."""
        data = self._disk.get(self._key(url))
        if data is None:
            data = self._client.download(url, cancelled)
            self._disk.put(self._key(url), data)
        return data

    def _remember(self, key: tuple[str, DecodeSpec], image: DecodedImage) -> None:
        previous = self._memory.pop(key, None)
        if previous:
            self._used -= previous.memory
        self._memory[key] = image
        self._used += image.memory
        for old in [k for k in self._memory if k[0] not in self._visible and k != key]:
            if self._used <= self._memory_limit:
                break
            self._used -= self._memory.pop(old).memory

    def _extra_job(
        self,
        pool: WorkerPool,
        work: Callable[[threading.Event], object],
        on_done: Callable[..., None],
        on_error: Callable[[Exception], None],
    ) -> Job:
        def finish(callback: Callable[..., None], value: object) -> None:
            self._extra.discard(job)
            callback(value)

        job = pool.submit(
            work,
            lambda result: finish(on_done, result),
            lambda error: finish(on_error, error),
            priority=Priority.VISIBLE,
            order=1,
        )
        self._extra.add(job)
        return job


def _default_memory_limit() -> int:
    """An eighth of this computer's memory, between 256 MB and 2 GB."""
    try:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError):
        total = 0
    return min(max(total // 8, 256 * _MB), 2048 * _MB)
