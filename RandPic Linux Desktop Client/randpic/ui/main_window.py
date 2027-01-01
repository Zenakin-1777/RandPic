"""The window: moves between screens, owns fullscreen, and locks the app."""

from __future__ import annotations

import base64
from dataclasses import dataclass

from PyQt6.QtCore import QByteArray, QEvent, QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QCloseEvent, QGuiApplication, QKeySequence, QScreen, QShortcut
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QApplication, QDialog, QStackedLayout, QWidget

from randpic import APP_NAME
from randpic.core.models import Playlist
from randpic.desktop.session_bus import DesktopLockWatcher
from randpic.services import Services
from randpic.ui import theme
from randpic.ui.editor_page import EditorPage
from randpic.ui.home_page import HomePage
from randpic.ui.lock_pages import LoginPage, SetPasswordPage
from randpic.ui.settings_page import SettingsPage
from randpic.ui.slideshow.page import SlideshowPage
from randpic.ui.widgets import confirm
from randpic.video.pane import opengl_works


@dataclass(frozen=True)
class PlayRequest:
    """What the command line, or a second start of the app, asked for."""

    playlist: str = ""  # a name; matched without regard to case
    last: bool = False
    reshuffle: bool = False
    fullscreen: bool | None = None  # None follows the settings
    monitor: str = ""
    autoplay_seconds: int = 0

    @property
    def plays(self) -> bool:
        return bool(self.playlist) or self.last


class MainWindow(QWidget):
    def __init__(self, services: Services) -> None:
        super().__init__()
        self._services = services
        self._slideshow: SlideshowPage | None = None
        self._request: PlayRequest | None = None
        self._locked = True
        self._fullscreen_for_slideshow = False
        self._maximized_before = False
        self._windowed_area = QRect()  # where the window was before fullscreen
        self._theme = services.settings.theme

        # Qt replaces a window when the first OpenGL widget is added to it, which would flash and
        # drop fullscreen at the first video. One that is there from the start prevents that.
        if opengl_works():
            QOpenGLWidget(self).hide()
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._home = HomePage(services)
        self._editor = EditorPage(services)
        self._settings = SettingsPage(services)
        for page in (self._home, self._editor, self._settings):
            self._stack.addWidget(page)

        self._home.play.connect(self._play)
        self._home.edit.connect(self._edit)
        self._home.open_settings.connect(self._open_settings)
        self._home.lock.connect(self.lock)
        self._editor.saved.connect(self._go_home)
        self._editor.cancelled.connect(self._go_home)
        self._settings.closed.connect(self._go_home)
        self._settings.was_reset.connect(self._ask_new_password)
        services.settings_changed.connect(self._settings_changed)

        self._minimised_timer = QTimer(self)
        self._minimised_timer.setSingleShot(True)
        self._minimised_timer.timeout.connect(self.lock)
        self._watcher = DesktopLockWatcher(self)
        self._watcher.locked.connect(self._desktop_locked)

        for keys, handler in (
            ("Ctrl+Q", self.close),
            ("Ctrl+W", self.close),
            ("Ctrl+,", self._open_settings),
        ):
            QShortcut(QKeySequence(keys), self).activated.connect(handler)
        # The slideshow has its own fullscreen and lock commands; these serve the other screens.
        for keys, handler in (("F11", self._toggle_fullscreen), ("Ctrl+L", self.lock)):
            for page in (self._home, self._editor, self._settings):
                shortcut = QShortcut(QKeySequence(keys), page)
                shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                shortcut.activated.connect(handler)

        self.setMinimumSize(720, 480)
        self.resize(1100, 740)
        self.restoreGeometry(QByteArray(base64.b64decode(services.store.config.window)))
        self._ask_password()

    # --- locking -------------------------------------------------------------------------

    def _ask_password(self) -> None:
        self._locked = True
        if self._services.store.config.lock is None:
            self._ask_new_password()
            return
        login = LoginPage(self._services)
        login.unlocked.connect(self._unlocked)
        login.reset.connect(self._ask_new_password)
        self._show_once(login)

    def _ask_new_password(self) -> None:
        self._locked = True
        page = SetPasswordPage(self._services)
        page.done.connect(self._unlocked)
        self._show_once(page)

    def _unlocked(self) -> None:
        self._locked = False
        self._go_home(connecting=not self._services.configured)
        if self._services.configured:
            self._serve_request()
        else:
            self._services.open_connection(self._connected)

    def _connected(self) -> None:
        if self._locked:
            return
        self._home.refresh()
        self._serve_request()

    def lock(self) -> None:
        if self._locked:
            return
        self._minimised_timer.stop()
        # Open dialogs and menus would otherwise stay usable on top of the lock screen.
        while popup := QApplication.activePopupWidget():
            popup.close()
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog):
                widget.reject()
        self._end_slideshow()
        self._ask_password()

    def _desktop_locked(self) -> None:
        if self._services.settings.lock_with_desktop:
            self.lock()

    # --- screens -------------------------------------------------------------------------

    def _show_once(self, page: QWidget) -> None:
        """Show a page that is thrown away as soon as another one is shown."""
        self._stack.addWidget(page)
        page.setProperty("temporary", True)
        self._show(page)

    def _show(self, page: QWidget) -> None:
        if self._locked and not isinstance(page, (LoginPage, SetPasswordPage)):
            return
        old = self._stack.currentWidget()
        self._stack.setCurrentWidget(page)
        page.setFocus()
        self.setWindowTitle(APP_NAME)
        if old is not None and old is not page and old.property("temporary"):
            self._stack.removeWidget(old)
            old.deleteLater()

    def _go_home(self, connecting: bool = False) -> None:
        self._show(self._home)
        self._home.refresh(connecting)

    def _open_settings(self) -> None:
        if self._locked or self._stack.currentWidget() is self._editor:
            return
        self._end_slideshow()
        self._settings.open()
        self._show(self._settings)

    def _edit(self, playlist_id: str) -> None:
        self._editor.open(self._services.store.playlist(playlist_id))
        self._show(self._editor)

    # --- slideshow -----------------------------------------------------------------------

    def handle(self, request: PlayRequest) -> None:
        """Do what the command line asked, now or once the app is unlocked."""
        self._request = request
        if not self._locked and self._services.configured:
            self._serve_request()

    def _serve_request(self) -> None:
        request, self._request = self._request, None
        if request is None:
            return
        config = self._services.store.config
        playlist = None
        if request.last:
            playlist = self._services.store.playlist(config.last_playlist_id)
        elif request.playlist:
            wanted = request.playlist.casefold()
            playlist = next((p for p in config.playlists if p.name.casefold() == wanted), None)
        if playlist:
            self._start(playlist, request)

    def _play(self, playlist_id: str, reshuffle: bool) -> None:
        playlist = self._services.store.playlist(playlist_id)
        if playlist and self._services.configured:
            self._start(playlist, PlayRequest(reshuffle=reshuffle))

    def _start(self, playlist: Playlist, request: PlayRequest) -> None:
        if self._locked:
            return
        self._end_slideshow()
        if request.autoplay_seconds:
            self._services.change_settings(interval_seconds=request.autoplay_seconds)
        page = SlideshowPage(self._services, playlist, reshuffle=request.reshuffle)
        self._slideshow = page
        page.left.connect(self._leave_slideshow)
        page.lock_requested.connect(self.lock)
        page.fullscreen_requested.connect(self._set_fullscreen)
        page.next_monitor_requested.connect(self._next_monitor)
        page.windowTitleChanged.connect(
            lambda title: self.setWindowTitle(f"{title} \u2013 {APP_NAME}")
        )
        self._services.store.update(last_playlist_id=playlist.id)
        self._show_once(page)
        settings = self._services.settings
        wanted = settings.start_fullscreen if request.fullscreen is None else request.fullscreen
        if wanted:
            self._enter_fullscreen(request.monitor or settings.monitor)
        self._report_window_state()
        if request.autoplay_seconds:
            page.start_autoplay()

    def _leave_slideshow(self) -> None:
        self._end_slideshow()
        self._go_home()

    def _end_slideshow(self) -> None:
        """Save the position and stop. The caller shows the next screen."""
        if self._slideshow is None:
            return
        self._slideshow.finish()
        self._slideshow = None
        if self._fullscreen_for_slideshow and self.isFullScreen():
            self._set_fullscreen(False)
        self._fullscreen_for_slideshow = False

    # --- fullscreen ----------------------------------------------------------------------

    def _toggle_fullscreen(self) -> None:
        self._set_fullscreen(not self.isFullScreen())

    def _set_fullscreen(self, fullscreen: bool) -> None:
        if fullscreen:
            self._enter_fullscreen()
        elif self.isFullScreen():
            self._leave_fullscreen()

    def _enter_fullscreen(self, monitor: str = "") -> None:
        if not self.isFullScreen():
            self._maximized_before = self.isMaximized()
            self._windowed_area = self.normalGeometry() if self.isMaximized() else self.geometry()
            self._save_geometry()
            # Entered during a slideshow, fullscreen ends with it.
            self._fullscreen_for_slideshow = self._slideshow is not None
        screens = QGuiApplication.screens()
        target = next((screen for screen in screens if screen.name() == monitor), None)
        if target and target is not self.screen():
            self._move_to(target)
        self.showFullScreen()

    def _leave_fullscreen(self) -> None:
        """Back to exactly where the window was, also after visiting other monitors."""
        self._fullscreen_for_slideshow = False
        self.showNormal()
        self.setGeometry(self._windowed_area)
        if self._maximized_before:
            self.showMaximized()

    def _next_monitor(self) -> None:
        screens, current = QGuiApplication.screens(), self.screen()
        if len(screens) < 2 or current is None:
            return
        target = screens[(screens.index(current) + 1) % len(screens)]
        if self.isFullScreen():
            self._move_to(target)
            self.showFullScreen()
        else:
            self._windowed_area = self.geometry()
            self._move_to(target)

    def _move_to(self, screen: QScreen) -> None:
        """Centre the window on ``screen`` at its normal size."""
        self.showNormal()  # window managers ignore moves of fullscreen and maximized windows
        available = screen.availableGeometry()
        size = self._windowed_area.size().boundedTo(available.size())
        area = QRect(QPoint(), size)
        area.moveCenter(available.center())
        self.setGeometry(area)

    # --- window events -------------------------------------------------------------------

    def _report_window_state(self) -> None:
        if self._slideshow:
            self._slideshow.window_state_changed(self.isFullScreen(), self.isMinimized())

    def _settings_changed(self) -> None:
        choice = self._services.settings.theme
        if choice != self._theme:
            self._theme = choice
            app = QApplication.instance()
            assert isinstance(app, QApplication)
            theme.apply(app, choice)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() != QEvent.Type.WindowStateChange:
            return
        minutes = self._services.settings.auto_lock_minutes
        if self.isMinimized() and minutes and not self._locked:
            self._minimised_timer.start(minutes * 60_000)
        elif not self.isMinimized():
            self._minimised_timer.stop()
        self._report_window_state()

    def _save_geometry(self) -> None:
        saved = base64.b64encode(self.saveGeometry().data()).decode("ascii")
        self._services.store.update(window=saved)

    def closeEvent(self, event: QCloseEvent) -> None:
        videos = self._services.videos
        if event.spontaneous() and videos and videos.saving:
            question = "A video is still being saved"
            if not confirm(self, question, "Closing now stops it.", "Close anyway"):
                event.ignore()
                return
        if not self.isFullScreen():  # otherwise it was saved on entering fullscreen
            self._save_geometry()
        self._end_slideshow()
        self.hide()
        self._services.shut_down()
        super().closeEvent(event)
