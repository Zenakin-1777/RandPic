from __future__ import annotations

import os
import ssl
import struct
import sys
import time
import zlib
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / "data"
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1"

from fake_imgserve import FakeServer, Library  # noqa: E402

from randpic.core.client import ImgServeClient  # noqa: E402
from randpic.core.models import Playlist, Source  # noqa: E402
from randpic.services import Services  # noqa: E402
from randpic.storage import app_lock, paths  # noqa: E402
from randpic.storage.config_store import ConfigStore  # noqa: E402
from randpic.storage.settings import Settings  # noqa: E402
from randpic.ui import theme  # noqa: E402
from randpic.ui.lock_pages import LoginPage  # noqa: E402
from randpic.ui.main_window import MainWindow  # noqa: E402
from randpic.ui.slideshow import videos as videos_module  # noqa: E402
from randpic.video import player  # noqa: E402

# Plays without drawing or sound, so no OpenGL and no sound card are needed.
player.VIDEO_OUTPUT = player.AUDIO_OUTPUT = "null"

SECRET = "s" * 64
Key = Qt.Key


def png(width: int, height: int, shade: int = 128) -> bytes:
    """A plain grey PNG, small enough to make hundreds of."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\0" + bytes([shade]) * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def media(tmp_path: Path) -> Path:
    """250 images in "Landscapes" and 30 in a folder whose name needs escaping."""
    root = tmp_path / "media"
    for name, count in (("Landscapes", 250), ("Käse & co", 30)):
        folder = root / name / "nested"
        folder.mkdir(parents=True)
        for number in range(count):
            (folder / f"{number:04}.png").write_bytes(png(64, 48, number % 256))
    return root


@pytest.fixture
def videos(media: Path, server: FakeServer) -> Path:
    """Adds two short videos to "Landscapes", and "Clips" with a broken and a longer one."""
    clips = media / "Clips"
    clips.mkdir()
    short = (DATA / "short.mp4").read_bytes()
    for name in ("a.mp4", "b.mp4"):
        (media / "Landscapes" / name).write_bytes(short)
    (clips / "broken.mp4").write_bytes(b"not a video at all" * 40)
    (clips / "long.webm").write_bytes((DATA / "long.webm").read_bytes())
    server.library.rescan()
    return media


@pytest.fixture
def server(media: Path, tmp_path: Path):
    running = FakeServer(Library(media, SECRET, page_size=100), tmp_path / "tls")
    yield running
    running.close()


@pytest.fixture
def client(server: FakeServer):
    context = ssl.create_default_context(cafile=str(server.certificate))
    connected = ImgServeClient(server.address, SECRET, ssl_context=context)
    yield connected
    connected.close()


class BlankPane(QWidget):
    """Stands in for ``VideoPane``, which needs OpenGL. The player in it is the real one."""

    def __init__(self, parent: QWidget, *, hardware_decoding: bool) -> None:
        super().__init__(parent)
        self.hide()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.player = player.Player(hardware_decoding=hardware_decoding, parent=self)
        self.view: tuple = ()

    def arrange(self, *view) -> None:
        self.view = view
        self.setGeometry(view[0])

    def grabFramebuffer(self) -> QImage:
        return self.grab().toImage()

    def close_player(self) -> None:
        self.player.close()


videos_module.VideoPane = BlankPane


# --- the whole app ------------------------------------------------------------------------

MIX = (Source("Landscapes"), Source("Käse & co"))


class MemorySecrets:
    persistent = True

    def __init__(self, secret=None):
        self.secret = secret

    def load(self):
        return self.secret

    def save(self, secret):
        self.secret = secret
        return True

    def erase(self):
        self.secret = None


def wait(condition, timeout=8.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        QTest.qWait(10)


@pytest.fixture(scope="session")
def qt():
    app = QApplication.instance() or QApplication(["randpic"])
    theme.apply(app, "dark")
    return app


@pytest.fixture
def home(tmp_path, monkeypatch, server):
    for name in ("CONFIG", "CACHE", "DATA"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / name.lower()))
    monkeypatch.setenv("SSL_CERT_FILE", str(server.certificate))
    monkeypatch.setattr(app_lock, "ITERATIONS", 1000)
    return tmp_path


@pytest.fixture
def launch(qt, home, server):
    """Start the app, by default set up and unlocked with one playlist."""
    windows = []

    def start(*, fresh=False, unlock=True, sources=MIX, **settings):
        store = ConfigStore(paths.config_file())
        secrets = MemorySecrets(None if fresh else SECRET)
        if not fresh and store.config.lock is None:
            defaults = {"server_address": server.address, "start_fullscreen": False}
            store.update(
                settings=Settings(**{**defaults, "save_folder": str(home / "out"), **settings}),
                lock=app_lock.create("open", 1000),
                playlists=(Playlist("Mix", tuple(sources), id="p1"),),
            )
        window = MainWindow(Services(store, secrets))
        window.resize(1000, 700)
        window.show()
        windows.append(window)
        if not fresh and unlock:
            sign_in(window)
        return window

    yield start
    for window in windows:
        window.close()
    assert player.wait_until_closed(5)


def sign_in(window, password="open", *, wait_for_home=True):
    page = window._stack.currentWidget()
    assert isinstance(page, LoginPage)
    QTest.keyClicks(page._field, password)
    QTest.keyClick(page._field, Key.Key_Return)
    if password == "open" and wait_for_home:
        wait(lambda: window._stack.currentWidget() is window._home and window._services.configured)


def play(window):
    window._play("p1", False)
    wait(lambda: showing(window._slideshow))
    return window._slideshow


def showing(show):
    return show._settled and all(show._settled) and show.canvas.cells[0].filled


def press(show, key, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(show, key, modifier)
