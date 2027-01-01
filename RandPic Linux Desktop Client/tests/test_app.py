"""The whole app, minus the window manager, against the stand-in server."""

from __future__ import annotations

import time

import pytest
from conftest import SECRET
from PyQt6.QtCore import QPoint, QPointF, Qt, QTimer
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton

from randpic.core import engine
from randpic.core.models import Playlist, Source
from randpic.services import Services
from randpic.storage import app_lock, paths
from randpic.storage.config_store import ConfigStore
from randpic.storage.settings import Settings
from randpic.ui import theme
from randpic.ui.home_page import PlaylistRow
from randpic.ui.lock_pages import LoginPage, SetPasswordPage
from randpic.ui.main_window import MainWindow, PlayRequest

Key = Qt.Key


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

    def start(*, fresh=False, unlock=True, **settings):
        store = ConfigStore(paths.config_file())
        secrets = MemorySecrets(None if fresh else SECRET)
        if not fresh and store.config.lock is None:
            defaults = {"server_address": server.address, "start_fullscreen": False}
            store.update(
                settings=Settings(**{**defaults, "save_folder": str(home / "out"), **settings}),
                lock=app_lock.create("open", 1000),
                playlists=(Playlist("Mix", (Source("Landscapes"), Source("Käse & co")), id="p1"),),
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
    return show._settled and all(show._settled) and show.canvas.cells[0].picture is not None


def press(show, key, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(show, key, modifier)


def test_first_run(launch, server):
    window = launch(fresh=True)
    page = window._stack.currentWidget()
    assert isinstance(page, SetPasswordPage)
    first, second = page.findChildren(QLineEdit)
    QTest.keyClicks(first, "hunter")
    QTest.keyClicks(second, "different")
    QTest.keyClick(second, Key.Key_Return)
    assert "don't match" in page.message.text()
    second.clear()
    QTest.keyClicks(second, "hunter")
    QTest.keyClick(second, Key.Key_Return)
    wait(lambda: window._stack.currentWidget() is window._home)
    assert not window._home._new.isEnabled()

    window._open_settings()
    settings = window._settings
    settings._address.setText("http://nope")
    settings._save_connection()
    assert "https" in settings._result.text()
    settings._address.setText(server.address)
    settings._secret.setText("short")
    settings._save_connection()
    assert "at least 32" in settings._result.text()
    settings._secret.setText(SECRET)
    settings._save_connection()
    wait(lambda: "Connected" in settings._result.text())
    assert settings._result.text() == "Connected. 2 folders, 280 images."
    # The secret never touches the settings file.
    assert SECRET not in paths.config_file().read_text()

    window._go_home()
    window._edit("")
    editor = window._editor
    wait(lambda: len(editor._folders) == 2)
    assert not editor._save.isEnabled()
    QTest.keyClicks(editor._name, "Holiday")
    folder = next(f for f in editor._folders if f.scope.name == "Landscapes")
    folder.check.click()
    folder._start.setValue(2)
    folder._to_end.setChecked(False)
    assert folder.source == Source("Landscapes", 1, 1)
    assert editor._summary.text() == "1 folder, about 100 images"
    editor._save.click()
    assert window._services.store.config.playlists[0].name == "Holiday"
    assert len(window._home.findChildren(PlaylistRow)) == 1


def test_wrong_password_and_forgotten_password(launch, monkeypatch):
    window = launch(unlock=False)
    page = window._stack.currentWidget()
    for _ in range(4):
        wait(page._submit.isEnabled)
        sign_in(window, "wrong")
        wait(lambda: page.message.text())
    wait(lambda: "Try again in" in page.message.text())
    assert not page._field.isEnabled()

    monkeypatch.setattr("randpic.ui.lock_pages.confirm", lambda *_: True)
    page._forgot()
    assert isinstance(window._stack.currentWidget(), SetPasswordPage)
    assert not paths.config_file().exists()
    wait(lambda: window._services.secrets.secret is None)


def test_moving_with_keyboard_and_mouse(launch):
    window = launch()
    show = play(window)
    first = show._shown[0]
    press(show, Key.Key_Right)
    assert show._engine.position == 1
    wait(lambda: showing(show))
    canvas, height = show.canvas, show.canvas.height() // 2
    left = Qt.MouseButton.LeftButton
    QTest.mouseClick(canvas, left, pos=QPoint(900, height))
    assert show._engine.position == 2
    QTest.mouseClick(canvas, left, pos=QPoint(50, height))
    QTest.mouseClick(canvas, Qt.MouseButton.BackButton, pos=QPoint(900, height))
    assert show._engine.position == 0
    wait(lambda: showing(show))
    assert show._shown[0] == first
    press(show, Key.Key_End)
    assert show._engine.position == 279
    press(show, Key.Key_PageUp)
    assert show._engine.position == 269


def test_wheel_adds_up_small_steps(launch):
    show = play(launch())

    def roll(delta, modifiers=Qt.KeyboardModifier.NoModifier):
        at = QPointF(500, 300)
        event = QWheelEvent(
            at, at, QPoint(), QPoint(0, delta), Qt.MouseButton.NoButton, modifiers,
            Qt.ScrollPhase.NoScrollPhase, False,
        )  # fmt: skip
        show.canvas.wheelEvent(event)

    for _ in range(8):
        roll(-30)
    assert show._engine.position == 2
    wait(lambda: showing(show))
    before = show.canvas.zoom_percent()
    roll(120, Qt.KeyboardModifier.ControlModifier)
    assert show.canvas.zoom_percent() > before
    assert show._engine.position == 2


def test_upcoming_images_are_ready(launch, server):
    show = play(launch(prefetch=5))
    wait(lambda: show._bottom.ready._marks == [True] * 5)
    requested = [path for _, path in server.library.log if "/images/" in path]
    assert len(requested) == len(set(requested)) == 6  # nothing twice, nothing extra
    press(show, Key.Key_Right)
    assert showing(show)  # at once, without waiting


def test_prefetch_can_be_turned_off(launch, server):
    show = play(launch(prefetch=0))
    QTest.qWait(200)
    assert len([path for _, path in server.library.log if "/images/" in path]) == 1
    press(show, Key.Key_Right)
    wait(lambda: showing(show))


def test_side_by_side_steps_by_the_number_shown(launch):
    show = play(launch())
    press(show, Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    wait(lambda: len(show._settled) == 3 and all(show._settled))
    press(show, Key.Key_Right)
    assert show._engine.position == 3
    wait(lambda: showing(show))
    assert [item.pos for item in show._shown] == [3, 4, 5]
    press(show, Key.Key_End)
    wait(lambda: showing(show))
    assert show.canvas.cells[1].picture is None  # nothing after the last image


def test_rescan_during_a_show(launch, server):
    window = launch(prefetch=0)
    show = play(window)
    old = show._engine.session_id
    server.library.rescan()
    press(show, Key.Key_Right)
    wait(lambda: show._engine.session_id != old and showing(show))
    assert show._pill.text() == engine.NOTICE_LIBRARY_UPDATED
    assert window._services.store.playlist("p1").session_id == show._engine.session_id


def test_missing_image_does_not_stop_the_show(launch, server):
    show = play(launch(prefetch=0))
    following = show._engine.item(1)
    _, files = server.library.scopes[following.scope]
    files[following.id].unlink()
    press(show, Key.Key_Right)
    wait(lambda: "couldn't be loaded" in show.canvas.cells[0].message)
    press(show, Key.Key_Right)
    wait(lambda: showing(show))
    assert show._engine.position == 2


def test_losing_the_server_and_trying_again(launch, server):
    window = launch()
    real, server.library.secret = server.library.secret, "z" * 64
    window._play("p1", False)
    show = window._slideshow
    wait(lambda: show._failure.isVisible())
    assert "wrong secret" in show._failure._text.text()
    server.library.secret = real
    show._failure._again.click()
    wait(lambda: showing(show))
    assert not show._failure.isVisible()


def test_autoplay_advances_and_waits_while_zoomed(launch):
    show = play(launch(interval_seconds=1))
    press(show, Key.Key_P)
    wait(lambda: show._engine.position == 1, 3)
    wait(lambda: showing(show))
    show.canvas.zoom_by(2)
    QTest.qWait(1300)
    assert show._engine.position == 1
    press(show, Key.Key_0)
    wait(lambda: show._engine.position == 2, 3)
    press(show, Key.Key_P)
    QTest.qWait(1300)
    assert show._engine.position == 2


def test_leaving_saves_the_place_and_resuming_returns_to_it(launch, server):
    window = launch()
    show = play(window)
    for _ in range(4):
        press(show, Key.Key_Right)
    session = show._engine.session_id
    press(show, Key.Key_Q)
    assert window._stack.currentWidget() is window._home
    wait(lambda: server.library.sessions[session].cursor == 4)
    row = window._home.findChildren(PlaylistRow)[-1]
    assert any(b.text() == "Resume" for b in row.findChildren(QPushButton))
    window.close()

    again = launch()
    again.handle(PlayRequest(last=True))
    wait(lambda: again._slideshow and showing(again._slideshow))
    assert again._slideshow._engine.position == 4
    assert again._slideshow._engine.session_id == session


def test_closing_the_window_sends_the_position(launch, server):
    window = launch()
    show = play(window)
    press(show, Key.Key_Right)
    session = show._engine.session_id
    window.close()
    assert server.library.sessions[session].cursor == 1


def test_locking_ends_the_show_and_forgets_images(launch):
    window = launch()
    show = play(window)
    loader = window._services.loader
    press(show, Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    assert isinstance(window._stack.currentWidget(), LoginPage)
    assert window._slideshow is None
    assert not loader._memory
    window._edit("")  # a late request can't show anything while locked
    window._play("p1", False)
    assert isinstance(window._stack.currentWidget(), LoginPage)
    sign_in(window)


def test_locking_closes_open_dialogs(launch):
    window = launch()
    show = play(window)
    QTimer.singleShot(200, window.lock)
    show._ask_position()  # blocks until the dialog closes
    assert isinstance(window._stack.currentWidget(), LoginPage)


def test_a_request_waits_for_the_password(launch):
    window = launch(unlock=False)
    window.handle(PlayRequest(playlist="mix", fullscreen=False))
    assert window._slideshow is None
    sign_in(window, wait_for_home=False)
    wait(lambda: window._slideshow and showing(window._slideshow))


def test_saving_the_original(launch, home, server):
    show = play(launch())
    item = show._shown[0]
    press(show, Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    wait(lambda: "Saved to" in show._pill.text())
    saved = list((home / "out").iterdir())
    assert [path.name for path in saved] == [f"{item.file_stem}.png"]
    assert saved[0].read_bytes() == server.library.scopes[item.scope][1][item.id].read_bytes()
    press(show, Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    wait(lambda: "Already saved" in show._pill.text())
    assert len(list((home / "out").iterdir())) == 1


def test_zooming_in_loads_every_pixel(launch, server):
    from conftest import png

    for _, files in server.library.scopes.values():
        for path in files[:]:
            path.write_bytes(png(2000, 1200))
    show = play(launch())
    cell = show.canvas.cells[0]
    assert cell.picture.image.width() == show.canvas.width()
    show.canvas.toggle_actual_size(QPointF(200, 200))
    assert show.canvas.zoom_percent() == 100
    wait(lambda: cell.levels)
    assert cell.levels[0].width() == 2000
    press(show, Key.Key_Right)
    wait(lambda: showing(show))
    assert show.canvas.cells[0].zoom is None  # the next image starts unzoomed


def test_deleted_settings_do_not_bypass_the_lock(launch):
    window = launch(unlock=False)
    window.close()
    paths.config_file().unlink()
    again = launch(fresh=True)
    again._services.secrets.secret = SECRET
    page = again._stack.currentWidget()
    for field in page.findChildren(QLineEdit):
        QTest.keyClicks(field, "attacker")
    page._save()
    wait(lambda: again._stack.currentWidget() is again._home)
    wait(lambda: again._services.secrets.secret is None)
    assert not again._services.configured
