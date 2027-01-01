"""One running copy per user. Starting the app again hands its arguments to the first copy."""

from __future__ import annotations

import json
import logging
import os

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from randpic import APP_ID

log = logging.getLogger(__name__)


class SingleInstance(QObject):
    arguments_received = pyqtSignal(list)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        self._name = f"{runtime}/{APP_ID}.socket" if runtime else f"{APP_ID}-{os.getuid()}"
        self._server: QLocalServer | None = None

    def hand_over(self, arguments: list[str]) -> bool:
        """Pass ``arguments`` to a running copy. Returns False if there is none."""
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if not socket.waitForConnected(500):
            return False
        socket.write(json.dumps(arguments).encode() + b"\n")
        return socket.waitForBytesWritten(1000)

    def listen(self) -> None:
        QLocalServer.removeServer(self._name)  # left behind if the app was killed
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._accept)
        if not self._server.listen(self._name):
            log.warning("cannot notice a second start: %s", self._server.errorString())

    def _accept(self) -> None:
        assert self._server is not None
        while socket := self._server.nextPendingConnection():
            socket.readyRead.connect(lambda socket=socket: self._read(socket))
            socket.disconnected.connect(socket.deleteLater)
            self._read(socket)  # the message may already have arrived

    def _read(self, socket: QLocalSocket) -> None:
        if not socket.canReadLine():
            return
        try:
            arguments = json.loads(socket.readLine().data())
        except ValueError:
            return
        if isinstance(arguments, list):
            self.arguments_received.emit([str(argument) for argument in arguments])
