"""Connects the Qt event loop to the parts of the app that don't know about it."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal


class MainThread(QObject):
    """Runs functions from any thread on the interface thread."""

    _requested = pyqtSignal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._closed = False
        self._requested.connect(self._run, type=Qt.ConnectionType.QueuedConnection)  # type: ignore[call-arg]

    def dispatch(self, call: Callable[[], None]) -> None:
        self._requested.emit(call)

    def close(self) -> None:
        """Drop whatever still arrives; the widgets it was meant for may be gone."""
        self._closed = True

    def _run(self, call: Callable[[], None]) -> None:
        if not self._closed:
            call()


class QtTimer:
    def __init__(self, timer: QTimer) -> None:
        self._timer = timer

    def cancel(self) -> None:
        self._timer.stop()


class QtScheduler(QObject):
    """The ``Scheduler`` the slideshow engine asks for."""

    def call_later(self, milliseconds: int, callback: Callable[[], None]) -> QtTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        timer.timeout.connect(timer.deleteLater)
        timer.start(milliseconds)
        return QtTimer(timer)
