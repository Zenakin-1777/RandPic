"""D-Bus and wallpaper, each in a private session bus with stand-in services."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(
    not shutil.which("dbus-run-session"), reason="needs dbus-run-session"
)


def run_in_session(script: str, tmp_path: Path, **environment: str) -> str:
    result = subprocess.run(
        ["dbus-run-session", "--", sys.executable, "-c", textwrap.dedent(script)],
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "HOME": str(tmp_path),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "XDG_CONFIG_HOME": str(tmp_path / "config"),
            "QT_QPA_PLATFORM": "offscreen",
            **environment,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_screen_is_kept_awake_and_released(tmp_path):
    pytest.importorskip("dbusmock")
    output = run_in_session(
        """
        import subprocess, sys, time
        from PyQt6.QtCore import QCoreApplication
        mock = subprocess.Popen(
            [sys.executable, "-m", "dbusmock", "org.gnome.SessionManager",
             "/org/gnome/SessionManager", "org.gnome.SessionManager"], stdout=subprocess.PIPE)
        time.sleep(1.5)
        import dbus
        service = dbus.SessionBus().get_object(
            "org.gnome.SessionManager", "/org/gnome/SessionManager")
        mocking = {"dbus_interface": "org.freedesktop.DBus.Mock"}
        service.AddMethod("", "Inhibit", "susu", "u", "ret = 77", **mocking)
        service.AddMethod("", "Uninhibit", "u", "", "", **mocking)
        app = QCoreApplication([])
        from randpic.desktop.session_bus import ScreenInhibitor
        inhibitor = ScreenInhibitor()
        inhibitor.set_active(True); inhibitor.set_active(True)
        print("active", inhibitor.active)
        inhibitor.set_active(False)
        print("active", inhibitor.active)
        for call in service.GetCalls(dbus_interface="org.freedesktop.DBus.Mock"):
            print(call[1], *[str(argument) for argument in call[2]])
        mock.terminate()
        """,
        tmp_path,
    )
    assert output.splitlines() == [
        "active True",
        "active False",
        "Inhibit randpic 0 Showing a slideshow 8",
        "Uninhibit 77",
    ]


def test_desktop_lock_is_noticed(tmp_path):
    output = run_in_session(
        """
        from PyQt6.QtCore import QCoreApplication, QTimer
        app = QCoreApplication([])
        from randpic.desktop.session_bus import DesktopLockWatcher
        watcher = DesktopLockWatcher()
        watcher.locked.connect(lambda: (print("locked"), app.quit()))
        # The sender must own the name for the subscription to match.
        import dbus
        from dbus.lowlevel import SignalMessage
        bus = dbus.SessionBus()
        bus.request_name("org.cinnamon.ScreenSaver")
        def send(active):
            signal = SignalMessage(
                "/org/cinnamon/ScreenSaver", "org.cinnamon.ScreenSaver", "ActiveChanged")
            signal.append(active, signature="b")
            bus.send_message(signal); bus.flush()
        QTimer.singleShot(300, lambda: send(False))
        QTimer.singleShot(600, lambda: (print("sending"), send(True)))
        QTimer.singleShot(5000, app.quit)
        app.exec()
        """,
        tmp_path,
    )
    assert output.splitlines() == ["sending", "locked"]


def test_wallpaper_on_cinnamon(tmp_path):
    schemas = Path("/usr/share/glib-2.0/schemas/org.cinnamon.desktop.background.gschema.xml")
    if not schemas.exists():
        pytest.skip("needs Cinnamon's settings schemas")
    output = run_in_session(
        """
        import os
        from pathlib import Path
        from randpic.desktop import wallpaper
        folder = Path(os.environ["HOME"]) / "wallpaper"
        assert wallpaper.supported()
        wallpaper.set_wallpaper(b"one", ".jpg", folder)
        wallpaper.set_wallpaper(b"two", ".jpg", folder)
        from gi.repository import Gio
        uri = Gio.Settings.new("org.cinnamon.desktop.background").get_string("picture-uri")
        print(Path(uri.removeprefix("file://")).read_text(), len(list(folder.iterdir())))
        """,
        tmp_path,
        XDG_CURRENT_DESKTOP="X-Cinnamon",
        GSETTINGS_BACKEND="keyfile",
    )
    assert output.split() == ["two", "1"]


def test_wallpaper_is_not_offered_elsewhere(monkeypatch):
    from randpic.desktop import wallpaper

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "sway")
    assert not wallpaper.supported()


@pytest.mark.skipif(not shutil.which("gnome-keyring-daemon"), reason="needs GNOME Keyring")
def test_secret_goes_to_the_keyring_and_nowhere_else(tmp_path):
    output = run_in_session(
        """
        import subprocess, time
        subprocess.run(["gnome-keyring-daemon", "--unlock", "--components=secrets", "-d"],
                       input=b"login", stdout=subprocess.DEVNULL, check=True)
        time.sleep(1)
        from randpic.storage.secret_store import SecretStore
        print(SecretStore().load())
        print(SecretStore().save("hunter2" * 5))
        print(SecretStore().save("hunter3" * 5))
        print(SecretStore().load())
        SecretStore().erase()
        print(SecretStore().load())
        """,
        tmp_path,
    )
    assert output.splitlines() == ["None", "True", "True", "hunter3" * 5, "None"]
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"hunter" not in path.read_bytes()


def test_without_a_keyring_the_secret_is_only_remembered(tmp_path):
    output = run_in_session(
        """
        from randpic.storage.secret_store import SecretStore
        store = SecretStore()
        print(store.load(), store.save("x" * 40), store.load() == "x" * 40, SecretStore().load())
        """,
        tmp_path,
        XDG_DATA_DIRS=str(tmp_path),
    )
    assert output.split() == ["None", "False", "True", "None"]
