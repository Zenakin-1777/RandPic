"""Starting the app: command line, single instance, and putting the pieces together."""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import signal
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import QApplication

from randpic import APP_ID, APP_NAME, __version__
from randpic.desktop.single_instance import SingleInstance
from randpic.services import Services
from randpic.storage import paths
from randpic.storage.config_store import ConfigStore
from randpic.storage.secret_store import SecretStore
from randpic.storage.settings import RANGES
from randpic.ui import theme
from randpic.ui.main_window import MainWindow, PlayRequest
from randpic.video.player import wait_until_closed

log = logging.getLogger(__name__)


def _seconds(text: str) -> int:
    low, high = RANGES["interval_seconds"]
    value = int(text)
    if not low <= value <= high:
        raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_ID,
        description="Shows images and videos from your imgserve server in random order.",
    )
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--play", metavar="NAME", default="", help="play the playlist called NAME")
    what.add_argument("--last", action="store_true", help="continue the playlist played last")
    parser.add_argument("--reshuffle", action="store_true", help="start over instead of resuming")
    size = parser.add_mutually_exclusive_group()
    size.add_argument(
        "--fullscreen", dest="fullscreen", action="store_true", default=None,
        help="use fullscreen, whatever the settings say",
    )  # fmt: skip
    size.add_argument(
        "--windowed", dest="fullscreen", action="store_false", help="stay in a window"
    )
    parser.add_argument("--monitor", default="", help="monitor for fullscreen, such as DP-1")
    parser.add_argument(
        "--autoplay", type=_seconds, default=0, metavar="SECONDS",
        help="go on every SECONDS",
    )  # fmt: skip
    parser.add_argument("--list-monitors", action="store_true", help="print monitor names and exit")
    parser.add_argument("--verbose", action="store_true", help="log details to the terminal")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser


def to_request(options: argparse.Namespace) -> PlayRequest:
    return PlayRequest(
        playlist=options.play,
        last=options.last,
        reshuffle=options.reshuffle,
        fullscreen=options.fullscreen,
        monitor=options.monitor,
        autoplay_seconds=options.autoplay,
    )


def main(arguments: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    parser = build_parser()
    options = parser.parse_args(arguments)
    logging.basicConfig(
        level=logging.DEBUG if options.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # httpx logs every request at INFO; the addresses are of no use and don't belong in a journal.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Without a hook PyQt aborts the process on any unexpected error in an event handler.
    sys.excepthook = lambda *error: log.error("unexpected error", exc_info=error)

    app = QApplication([APP_ID])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    QGuiApplication.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon.fromTheme(APP_ID))

    if options.list_monitors:
        for screen in app.screens():
            size = screen.size() * screen.devicePixelRatio()
            print(f"{screen.name()}  {size.width()}x{size.height()}")
        return 0

    instance = SingleInstance()
    if instance.hand_over(arguments):
        return 0
    instance.listen()
    shutil.rmtree(paths.opened_dir(), ignore_errors=True)

    services = Services(ConfigStore(paths.config_file()), SecretStore())
    theme.apply(app, services.settings.theme)
    window = MainWindow(services)
    window.handle(to_request(options))
    window.show()

    def second_start(received: list[str]) -> None:
        window.setWindowState(window.windowState() & ~window.windowState().WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()
        window.handle(to_request(parser.parse_args(received)))

    instance.arguments_received.connect(second_start)

    # Let Ctrl+C and a normal "kill" close the window properly, saving the position. Python only
    # handles signals while running Python code, hence the timer.
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: window.close())
    heartbeat = QTimer()
    heartbeat.start(500)
    heartbeat.timeout.connect(lambda: None)
    code = app.exec()
    if not wait_until_closed(3.0):
        # A player still waits for the server. Python can't end cleanly with libmpv calling into it.
        log.warning("a video player didn't stop in time")
        os._exit(code)
    return code
