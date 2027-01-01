"""A video on the server, readable and seekable like a local file.

The video player asks for bytes at arbitrary positions. This turns that into as few signed range
requests as possible: one that stays open while reading goes forward, and a new one after a jump.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from randpic.core.client import MAX_ATTEMPTS, ImgServeClient, RangeStream
from randpic.core.errors import AuthRejected, Cancelled, ImgServeError, TimedOut, Unreachable

log = logging.getLogger(__name__)

# Reading on over a short gap is faster than a new request.
_SKIP = 512 * 1024
# Failures that a new request may well get past: connections that sat idle while the video was
# paused are closed by proxies, and by the server after two minutes.
_TEMPORARY = (AuthRejected, TimedOut, Unreachable)


@dataclass(frozen=True)
class Head:
    """The first bytes of a video, loaded before it is played."""

    data: bytes
    total: int


class RemoteFile:
    """Used by one reader thread. ``cancel`` may be called from any thread."""

    def __init__(self, client: ImgServeClient, url: str, head: Head | None = None) -> None:
        self._client = client
        self._url = url
        self._head = head or Head(b"", 0)
        self._position = 0
        self._stream: RangeStream | None = None
        self._stream_at = 0
        self._lock = threading.Lock()  # guards _stream against cancel
        self._cancelled = False
        self.error: ImgServeError | None = None  # why reading failed, for the user

    @property
    def size(self) -> int:
        """Total length in bytes. The first use may contact the server."""
        if not self._head.total:
            self._connect()
        return self._head.total

    def seek(self, position: int) -> int:
        self._position = position
        return position

    def read(self, size: int) -> bytes:
        """At least one byte and at most ``size``; empty only at the end of the file."""
        if self._head.total and self._position >= self._head.total:
            return b""
        if self._position < len(self._head.data):
            data = self._head.data[self._position : self._position + size]
        else:
            data = self._read_remote(size)
        self._position += len(data)
        return data

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._stream:
                self._stream.abort()

    def close(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
        if stream:
            stream.close()

    # --- network -------------------------------------------------------------------------

    def _read_remote(self, size: int) -> bytes:
        failures = 0
        while True:
            try:
                if self._stream is None or not 0 <= self._position - self._stream_at <= _SKIP:
                    self._connect()
                assert self._stream is not None
                while self._stream_at < self._position:
                    self._stream_at += len(self._next(self._position - self._stream_at))
                data = self._next(size)
                self._stream_at += len(data)
                return data
            except _TEMPORARY as error:
                self.close()
                failures += 1
                if self._cancelled:
                    raise Cancelled from error
                if failures >= MAX_ATTEMPTS:
                    self.error = error
                    raise
                log.debug("video transfer interrupted, continuing at byte %d", self._position)
            except ImgServeError as error:
                self.error = error
                raise

    def _next(self, size: int) -> bytes:
        assert self._stream is not None
        data = self._stream.read(size)
        if self._cancelled:
            raise Cancelled
        if not data:  # ended before the file did
            raise Unreachable
        return data

    def _connect(self) -> None:
        self.close()
        if self._cancelled:
            raise Cancelled
        try:
            stream = self._client.open_stream(self._url, self._position)
        except ImgServeError as error:
            self.error = error
            raise
        with self._lock:
            self._stream, self._stream_at = stream, self._position
            cancelled = self._cancelled
        self.error = None
        self._head = Head(self._head.data, stream.total)
        if cancelled:
            raise Cancelled
