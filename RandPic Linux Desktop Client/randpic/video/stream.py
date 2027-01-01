"""Lets libmpv read videos through our own signed client instead of opening addresses itself.

python-mpv can do this too, but copies one byte at a time in Python, which is too slow for 4K.
"""

from __future__ import annotations

import ctypes
import itertools
import logging
from collections.abc import Callable
from typing import Any

from randpic.core.errors import Cancelled, ImgServeError
from randpic.core.remote_file import RemoteFile

log = logging.getLogger(__name__)

SCHEME = "randpic"
_LOADING_FAILED = -13
_GENERIC_ERROR = -20


class StreamBridge:
    """Answers libmpv's requests for ``randpic://<number>`` with the file ``find(number)`` gives.

    libmpv calls in from its own threads. The object must live as long as the player does.
    """

    def __init__(self, mpv: Any, handle: Any, find: Callable[[int], RemoteFile | None]) -> None:
        self._find = find
        self._files: dict[int, RemoteFile] = {}
        self._cookies = itertools.count(1)
        self._open = mpv.StreamOpenFn(self._on_open)
        self._read = mpv.StreamReadFn(self._on_read)
        self._seek = mpv.StreamSeekFn(self._on_seek)
        self._size = mpv.StreamSizeFn(self._on_size)
        self._close = mpv.StreamCloseFn(self._on_close)
        self._cancel = mpv.StreamCancelFn(self._on_cancel)
        result = mpv.backend.mpv_stream_cb_add_ro(handle, SCHEME.encode(), None, self._open)
        if result is not None and int(result) < 0:
            raise RuntimeError(f"libmpv refused the stream protocol ({result})")

    def _on_open(self, _: Any, address: bytes, info: Any) -> int:
        try:
            file = self._find(int(address.rpartition(b"/")[2]))
            if file is None:
                return _LOADING_FAILED
            log.debug("video of %d bytes opened", file.size)
        except (ImgServeError, Cancelled) as error:
            log.debug("video could not be opened: %s", error)
            return _LOADING_FAILED
        except Exception:
            log.exception("unexpected error while opening a video")
            return _LOADING_FAILED
        cookie = next(self._cookies)
        self._files[cookie] = file
        callbacks = info.contents
        callbacks.cookie = cookie
        callbacks.read, callbacks.seek = self._read, self._seek
        callbacks.size, callbacks.close = self._size, self._close
        callbacks.cancel = self._cancel
        return 0

    def _on_read(self, cookie: int, buffer: Any, size: int) -> int:
        try:
            data = self._files[cookie].read(size)
        except (ImgServeError, Cancelled):
            return -1  # the file remembers why
        except Exception:
            log.exception("unexpected error while reading a video")
            return -1
        ctypes.memmove(buffer, data, len(data))
        return len(data)

    def _on_seek(self, cookie: int, position: int) -> int:
        return self._files[cookie].seek(position)

    def _on_size(self, cookie: int) -> int:
        try:
            return self._files[cookie].size
        except Exception:
            return _GENERIC_ERROR

    def _on_close(self, cookie: int) -> None:
        self._files.pop(cookie).close()

    def _on_cancel(self, cookie: int) -> None:
        if file := self._files.get(cookie):
            file.cancel()
