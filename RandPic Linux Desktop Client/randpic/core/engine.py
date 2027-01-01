"""The slideshow's brain: walks the server's shuffled list one position at a time.

Implements section 5 of the client specification. It knows nothing about Qt, images or videos; it is
driven from one thread and reports back through an ``EngineListener``.
"""

from __future__ import annotations

import logging
from typing import Protocol

from randpic.core.client import ImgServeClient
from randpic.core.errors import ApiError
from randpic.core.models import Item, SessionInfo, Source
from randpic.core.tasks import Job, Scheduler, TaskRunner, Timer

log = logging.getLogger(__name__)

WINDOW_SIZE = 100
CURSOR_DEBOUNCE_MS = 1500

NOTICE_LIBRARY_UPDATED = "Library was updated, reshuffled"
NOTICE_END = "End of playlist, reshuffled"
NOTICE_RESHUFFLED = "Reshuffled"
NOTICE_EXPIRED = "The saved order expired, reshuffled"
NOTICE_FIRST = "This is the start of the playlist"


class EngineListener(Protocol):
    def session_started(self, session: SessionInfo) -> None:
        """A session is ready. Remember its id to resume later."""

    def position_changed(self, position: int, total: int) -> None:
        """The current position moved. Its item may not be known yet."""

    def items_changed(self) -> None:
        """More items are known around the current position."""

    def notice(self, text: str) -> None:
        """Something worth a brief mention happened."""

    def failed(self, message: str) -> None:
        """The slideshow cannot continue until ``retry`` succeeds."""


class SlideshowEngine:
    def __init__(
        self,
        client: ImgServeClient,
        tasks: TaskRunner,
        scheduler: Scheduler,
        listener: EngineListener,
        sources: tuple[Source, ...],
        session_id: str | None = None,
    ) -> None:
        self._client = client
        self._tasks = tasks
        self._scheduler = scheduler
        self._listener = listener
        self._sources = sources
        self._saved_session_id = session_id
        self._session: SessionInfo | None = None
        self._position = 0
        self._ahead = 0
        self._windows: dict[int, list[Item]] = {}
        self._loading: dict[int, Job] = {}
        self._opening: Job | None = None  # resuming or creating a session
        self._retry_notice: str | None = None
        self._failed = False
        self._cursor_timer: Timer | None = None
        self._cursor_sent: int | None = None
        self._closed = False

    # --- state ---------------------------------------------------------------------------

    @property
    def ready(self) -> bool:
        return self._session is not None and self._opening is None and not self._closed

    @property
    def session_id(self) -> str | None:
        return self._session.session_id if self._session else None

    @property
    def position(self) -> int:
        return self._position

    @property
    def total(self) -> int:
        return self._session.total if self._session else 0

    def item(self, position: int) -> Item | None:
        """The item at ``position`` if its window is loaded."""
        window = self._windows.get(position // WINDOW_SIZE)
        index = position % WINDOW_SIZE
        return window[index] if window and 0 <= index < len(window) else None

    # --- commands ------------------------------------------------------------------------

    def start(self, *, reshuffle: bool = False) -> None:
        if self._saved_session_id and not reshuffle:
            self._resume(self._saved_session_id)
        else:
            self._create_session(None)

    def set_lookahead(self, items: int) -> None:
        """Keep items known at least this far ahead of the current position."""
        self._ahead = max(0, items)
        self._load_windows()

    def next(self, step: int = 1) -> None:
        """Go forward. Past the last item the playlist is reshuffled and starts again."""
        if not self.ready:
            return
        if self._position + step >= self.total:
            self._create_session(NOTICE_END)
        else:
            self._move_to(self._position + step)

    def previous(self, step: int = 1) -> None:
        if not self.ready:
            return
        if self._position == 0:
            self._listener.notice(NOTICE_FIRST)
        else:
            self._move_to(self._position - step)

    def seek(self, position: int) -> None:
        if self.ready:
            self._move_to(position)

    def reshuffle(self) -> None:
        if self._opening is None:
            self._create_session(NOTICE_RESHUFFLED)

    def library_updated(self, item: Item) -> None:
        """A file answered 410 Gone. Ignored if its session was already replaced."""
        if self.ready and self.item(item.pos) == item:
            self._create_session(NOTICE_LIBRARY_UPDATED)

    def retry(self) -> None:
        """Repeat whatever last failed."""
        if not self._failed or self._closed:
            return
        self._failed = False
        if self._session is None and self._saved_session_id:
            self._resume(self._saved_session_id)
        elif self._session is None or self._retry_notice is not None:
            self._create_session(self._retry_notice)
        else:
            self._load_windows()

    def close(self) -> None:
        """Stop, and send the final position. Drain the task runner before exiting the app."""
        if self._closed:
            return
        self._closed = True
        if self._opening:
            self._opening.cancel()
        for job in self._loading.values():
            job.cancel()
        self._flush_cursor()

    # --- sessions ------------------------------------------------------------------------

    def _resume(self, session_id: str) -> None:
        def resumed(session: SessionInfo) -> None:
            self._opening = None
            if session.stale:
                self._create_session(NOTICE_LIBRARY_UPDATED)
            elif session.total < 1:
                self._create_session(None)
            else:
                self._adopt(session, min(max(session.cursor, 0), session.total - 1))

        def failed(error: Exception) -> None:
            self._opening = None
            if isinstance(error, ApiError) and (error.is_gone or error.is_missing):
                self._create_session(NOTICE_LIBRARY_UPDATED if error.is_gone else None)
            else:
                self._fail(error)

        self._opening = self._tasks.submit(
            lambda _: self._client.session(session_id), resumed, failed
        )

    def _create_session(self, notice: str | None) -> None:
        replaced = self._session.session_id if self._session else self._saved_session_id
        self._retry_notice = notice

        def created(session: SessionInfo) -> None:
            self._opening = None
            self._retry_notice = None
            if replaced:
                # The server would drop it eventually; this just tidies up. Failure is harmless.
                self._tasks.submit(lambda _: self._client.delete_session(replaced))
            self._adopt(session, 0)
            if notice:
                self._listener.notice(notice)

        def failed(error: Exception) -> None:
            self._opening = None
            self._fail(error)

        self._cancel_cursor_timer()
        self._opening = self._tasks.submit(
            lambda _: self._client.create_session(self._sources), created, failed
        )

    def _adopt(self, session: SessionInfo, position: int) -> None:
        for job in self._loading.values():
            job.cancel()
        self._loading.clear()
        self._windows.clear()
        self._session = session
        self._saved_session_id = session.session_id
        self._position = self._cursor_sent = position
        self._failed = False
        self._listener.session_started(session)
        self._listener.position_changed(position, session.total)
        self._load_windows()

    def _fail(self, error: Exception) -> None:
        self._failed = True
        self._listener.failed(str(error))

    # --- walking -------------------------------------------------------------------------

    def _move_to(self, position: int) -> None:
        position = min(max(position, 0), self.total - 1)
        if position == self._position:
            return
        self._position = position
        self._schedule_cursor()
        self._listener.position_changed(position, self.total)
        self._load_windows()

    def _load_windows(self) -> None:
        """Fetch the windows around the position and drop those more than one window away."""
        if not self.ready or self._closed:
            return
        current = self._position // WINDOW_SIZE
        last = (self.total - 1) // WINDOW_SIZE
        first_needed = max(0, self._position - 2) // WINDOW_SIZE
        last_needed = min(last, (self._position + self._ahead) // WINDOW_SIZE)
        keep = range(min(current - 1, first_needed), max(current + 1, last_needed) + 1)
        for index in [index for index in self._windows if index not in keep]:
            del self._windows[index]
        for index in [index for index in self._loading if index not in keep]:
            self._loading.pop(index).cancel()
        # The current window first: it is the one the user may be waiting for.
        needed = sorted(range(first_needed, last_needed + 1), key=lambda i: abs(i - current))
        for index in needed:
            if index not in self._windows and index not in self._loading:
                self._load_window(index)

    def _load_window(self, index: int) -> None:
        assert self._session is not None
        session_id = self._session.session_id

        def loaded(items: list[Item]) -> None:
            self._loading.pop(index, None)
            self._windows[index] = items
            self._failed = False
            self._listener.items_changed()

        def failed(error: Exception) -> None:
            self._loading.pop(index, None)
            if isinstance(error, ApiError) and (error.is_gone or error.is_missing):
                if self.ready:
                    gone = error.is_gone
                    self._create_session(NOTICE_LIBRARY_UPDATED if gone else NOTICE_EXPIRED)
            elif index == self._position // WINDOW_SIZE:
                self._fail(error)
            else:
                log.info("could not load the next part of the list: %s", error)

        self._loading[index] = self._tasks.submit(
            lambda _: self._client.items(session_id, index * WINDOW_SIZE, WINDOW_SIZE),
            loaded,
            failed,
        )

    # --- position reporting --------------------------------------------------------------

    def _schedule_cursor(self) -> None:
        self._cancel_cursor_timer()
        self._cursor_timer = self._scheduler.call_later(CURSOR_DEBOUNCE_MS, self._flush_cursor)

    def _cancel_cursor_timer(self) -> None:
        if self._cursor_timer:
            self._cursor_timer.cancel()
            self._cursor_timer = None

    def _flush_cursor(self) -> None:
        self._cancel_cursor_timer()
        if self._session is None or self._cursor_sent == self._position:
            return
        session_id, position = self._session.session_id, self._position
        self._cursor_sent = position
        # A convenience for resuming, so failures are ignored.
        self._tasks.submit(lambda _: self._client.save_cursor(session_id, position))
