"""Original image files on disk, dropped least-recently-used first."""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import threading
from pathlib import Path

log = logging.getLogger(__name__)


class DiskCache:
    """Keyed by full image URL.

    The URL contains the folder, generation and id, so an entry can never describe a different
    image later and needs no revalidation. Thread-safe. Disk errors only cost a re-download.
    """

    def __init__(self, directory: Path, limit_bytes: int) -> None:
        self._directory = directory
        self._limit = limit_bytes
        self._lock = threading.Lock()
        self._used: int | None = None  # measured on first use

    @property
    def enabled(self) -> bool:
        return self._limit > 0

    def set_limit(self, limit_bytes: int) -> None:
        with self._lock:
            self._limit = limit_bytes
            self._evict()

    def get(self, url: str) -> bytes | None:
        path = self._path(url)
        try:
            data = path.read_bytes()
            os.utime(path)  # marks it as recently used
            return data
        except OSError:
            return None

    def contains(self, url: str) -> bool:
        return self._path(url).exists()

    def put(self, url: str, data: bytes) -> None:
        if not 0 < len(data) <= self._limit:
            return
        try:
            self._directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle, temporary = tempfile.mkstemp(dir=self._directory, prefix=".new-")
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(data)
                os.replace(temporary, self._path(url))
            except OSError:
                Path(temporary).unlink(missing_ok=True)
                raise
        except OSError as error:
            log.warning("could not write to the image cache: %s", error)
            return
        with self._lock:
            if self._used is not None:
                self._used += len(data)
            self._evict()

    def size(self) -> int:
        return sum(size for _, size, _ in self._entries())

    def clear(self) -> None:
        with self._lock:
            for _, _, path in self._entries():
                path.unlink(missing_ok=True)
            self._used = 0

    def _path(self, url: str) -> Path:
        return self._directory / hashlib.sha256(url.encode()).hexdigest()

    def _entries(self) -> list[tuple[float, int, Path]]:
        entries = []
        try:
            with os.scandir(self._directory) as files:
                for file in files:
                    try:
                        info = file.stat()
                    except OSError:
                        continue
                    entries.append((info.st_mtime, info.st_size, Path(file.path)))
        except OSError:
            pass
        return entries

    def _evict(self) -> None:
        """Remove the oldest files down to 90% of the limit, so it doesn't run on every write."""
        if self._used is not None and self._used <= self._limit:
            return
        entries = sorted(self._entries())
        used = sum(size for _, size, _ in entries)
        if used > self._limit:
            target = self._limit * 9 // 10
            for _, size, path in entries:
                if used <= target:
                    break
                try:
                    path.unlink(missing_ok=True)
                    used -= size
                except OSError as error:
                    log.warning("could not trim the image cache: %s", error)
        self._used = used
