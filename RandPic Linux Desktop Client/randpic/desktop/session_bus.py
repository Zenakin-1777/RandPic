"""D-Bus: keeping the screen awake, and noticing when the desktop locks or suspends."""

from __future__ import annotations

import logging

from PyQt6.QtCore import QMetaType, QObject, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusInterface, QDBusMessage

from randpic import APP_ID

log = logging.getLogger(__name__)

_IDLE = 8  # org.gnome.SessionManager's flag for "don't consider the session idle"
_REASON = "Showing a slideshow"

# Cinnamon first; the others cover Mint's MATE and Xfce editions and GNOME-based desktops.
_SCREENSAVERS = (
    ("org.cinnamon.ScreenSaver", "/org/cinnamon/ScreenSaver"),
    ("org.mate.ScreenSaver", "/org/mate/ScreenSaver"),
    ("org.xfce.ScreenSaver", "/org/xfce/ScreenSaver"),
    ("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver"),
    ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"),
)


def _uint(value: int) -> QDBusArgument:
    return QDBusArgument(value, QMetaType.Type.UInt.value)  # type: ignore[call-overload]


class ScreenInhibitor:
    """Stops the screen from blanking while active.

    The desktop also ends the inhibition by itself if the app exits without releasing it.
    """

    def __init__(self) -> None:
        self._release: tuple[QDBusInterface, str, int] | None = None
        self._supported = True

    @property
    def active(self) -> bool:
        return self._release is not None

    def set_active(self, active: bool) -> None:
        if active == self.active or not self._supported:
            return
        if active:
            self._inhibit()
        else:
            assert self._release is not None
            interface, method, cookie = self._release
            interface.call(method, _uint(cookie))
            self._release = None

    def _inhibit(self) -> None:
        # Cinnamon, MATE and GNOME all implement the first; Xfce and KDE the second.
        attempts = (
            (
                "org.gnome.SessionManager",
                "/org/gnome/SessionManager",
                "Uninhibit",
                (APP_ID, _uint(0), _REASON, _uint(_IDLE)),
            ),
            (
                "org.freedesktop.ScreenSaver",
                "/org/freedesktop/ScreenSaver",
                "UnInhibit",
                (APP_ID, _REASON),
            ),
        )
        for service, path, release_method, arguments in attempts:
            interface = QDBusInterface(service, path, service, QDBusConnection.sessionBus())
            if not interface.isValid():
                continue
            interface.setTimeout(2000)
            reply = interface.call("Inhibit", *arguments)
            if reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments():
                self._release = (interface, release_method, int(reply.arguments()[0]))
                return
            log.info("%s declined to keep the screen awake: %s", service, reply.errorMessage())
        self._supported = False
        log.warning("nothing on this desktop can keep the screen awake")


class DesktopLockWatcher(QObject):
    """Emits ``locked`` when the desktop's lock screen starts or the computer suspends."""

    locked = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        for service, path in _SCREENSAVERS:
            QDBusConnection.sessionBus().connect(
                service, path, service, "ActiveChanged", self._changed
            )
        QDBusConnection.systemBus().connect(
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "PrepareForSleep",
            self._changed,
        )

    @pyqtSlot(bool)
    def _changed(self, active: bool) -> None:
        if active:
            self.locked.emit()
