"""The slideshow screen: connects the engine, the image loader, the canvas and the controls."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QGuiApplication, QImage, QKeySequence, QResizeEvent
from PyQt6.QtWidgets import QFileDialog, QInputDialog, QLabel, QMenu, QWidget

from randpic.core.engine import SlideshowEngine
from randpic.core.errors import ApiError
from randpic.core.models import Item, Playlist, SessionInfo
from randpic.core.tasks import Job
from randpic.desktop import wallpaper
from randpic.desktop.session_bus import ScreenInhibitor
from randpic.imaging.decoder import DecodeSpec, decode, file_extension
from randpic.services import Services
from randpic.storage import paths
from randpic.storage.settings import RANGES
from randpic.ui.icons import ON_IMAGE, icon
from randpic.ui.saving import default_folder, save_copy
from randpic.ui.slideshow.canvas import ZOOM_STEP, Canvas
from randpic.ui.slideshow.commands import COMMANDS
from randpic.ui.slideshow.hud import BottomBar, FailurePanel, HelpPanel, InfoPanel, TopBar

log = logging.getLogger(__name__)

PREFETCH_BEHIND = 2
HUD_HIDE_MS = 2500
NOTICE_MS = 3000
SPINNER_DELAY_MS = 350
RESIZE_SETTLE_MS = 180
_TOP_EDGE, _BOTTOM_EDGE = 70, 110  # how close to an edge the pointer brings up the controls
_LOAD_FAILED = "This image couldn't be loaded. Click to continue."


class SlideshowPage(QWidget):
    """Create one per slideshow and call ``finish`` when it is over."""

    left = pyqtSignal()
    lock_requested = pyqtSignal()
    fullscreen_requested = pyqtSignal(bool)
    next_monitor_requested = pyqtSignal()

    def __init__(self, services: Services, playlist: Playlist, *, reshuffle: bool = False) -> None:
        super().__init__()
        assert services.client is not None
        assert services.loader is not None
        self._services = services
        self._loader = services.loader
        self._playlist = playlist
        self._shown: list[Item | None] = []  # what each cell is meant to show
        self._settled: list[bool] = []  # whether each cell shows it, or its error
        self._detail_jobs: dict[int, Job] = {}
        self._advanced_by_timer = False
        self._fade_pending = False
        self._fullscreen = False
        self._finished = False
        self._size_known = False  # decoding waits for the final (fullscreen) size
        self._inhibitor = ScreenInhibitor()

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.canvas = Canvas(self)
        self._actions = self._make_actions()
        self._top = TopBar(self._actions, self)
        self._bottom = BottomBar(self._actions, self)
        self._info = InfoPanel(self)
        self._help = HelpPanel(self)
        self._failure = FailurePanel(self)
        self._pill = QLabel(self)
        self._pill.setObjectName("pill")
        self._pill.setTextFormat(Qt.TextFormat.PlainText)
        self._pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._pill.hide()
        self._top.name.setText(playlist.name)

        self._hud_timer = self._timer(HUD_HIDE_MS, self._hide_controls)
        self._pill_timer = self._timer(NOTICE_MS, self._pill.hide)
        self._spinner_timer = self._timer(SPINNER_DELAY_MS, self._show_spinners)
        self._resize_timer = self._timer(RESIZE_SETTLE_MS, self._viewport_settled)
        self._autoplay_timer = self._timer(0, self._autoplay_step)

        self.canvas.forward.connect(self._next)
        self.canvas.backward.connect(self._previous)
        self.canvas.menu_requested.connect(self._show_menu)
        self.canvas.pointer_moved.connect(self._pointer_moved)
        self.canvas.viewport_changed.connect(self._resize_timer.start)
        self.canvas.view_changed.connect(self._view_changed)
        self.canvas.detail_needed.connect(self._load_detail)
        self._bottom.sought.connect(self._seek)
        self._failure.retry.connect(self._retry)
        self._failure.leave.connect(self.left)
        self._loader.ready.connect(self._image_ready)
        self._loader.failed.connect(self._image_failed)
        services.settings_changed.connect(self._apply_settings)

        self._engine = SlideshowEngine(
            services.client,
            services.tasks,
            services.scheduler,
            self,
            playlist.sources,
            playlist.session_id,
        )
        self._spec = DecodeSpec(1, 1)
        self._apply_settings()
        self._engine.start(reshuffle=reshuffle)
        self._show_controls()

    def _timer(self, milliseconds: int, callback: Callable[[], object]) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(milliseconds)
        timer.timeout.connect(callback)
        return timer

    def finish(self) -> None:
        """Send the final position and release everything the slideshow holds."""
        if self._finished:
            return
        self._finished = True
        self._remember_progress()
        self._engine.close()
        self._cancel_details()
        self._loader.ready.disconnect(self._image_ready)
        self._loader.failed.disconnect(self._image_failed)
        self._services.settings_changed.disconnect(self._apply_settings)
        self._loader.forget_decoded()
        for timer in self.findChildren(QTimer):
            timer.stop()
        for cell in self.canvas.cells:
            cell.stop()
        self._inhibitor.set_active(False)

    # --- commands ------------------------------------------------------------------------

    def _make_actions(self) -> dict[str, QAction]:
        handlers: dict[str, Callable[[], object]] = {
            "next": self._next,
            "previous": self._previous,
            "forward_10": lambda: self._skip(10),
            "back_10": lambda: self._skip(-10),
            "first": lambda: self._seek(0),
            "last": lambda: self._seek(self._engine.total - 1),
            "jump": self._ask_position,
            "reshuffle": lambda: self._engine.reshuffle(),
            "autoplay": self._autoplay_changed,
            "slower": lambda: self._change_interval(1),
            "faster": lambda: self._change_interval(-1),
            "fullscreen": lambda: self.fullscreen_requested.emit(not self._fullscreen),
            "next_monitor": self.next_monitor_requested.emit,
            "columns_1": lambda: self._set("columns", 1),
            "columns_2": lambda: self._set("columns", 2),
            "columns_3": lambda: self._set("columns", 3),
            "fit": lambda: self._set_scale("fit"),
            "fill": lambda: self._set_scale("fill"),
            "actual": lambda: self._set_scale("actual"),
            "zoom_in": lambda: self.canvas.zoom_by(ZOOM_STEP),
            "zoom_out": lambda: self.canvas.zoom_by(1 / ZOOM_STEP),
            "zoom_reset": self.canvas.reset_view,
            "rotate_right": lambda: self.canvas.rotate(90),
            "rotate_left": lambda: self.canvas.rotate(-90),
            "backdrop": self._toggle_backdrop,
            "save": self._save,
            "save_as": self._save_as,
            "copy": self._copy,
            "open": self._open_externally,
            "wallpaper": self._use_as_wallpaper,
            "info": self._toggle_info,
            "pin": self._pin_changed,
            "help": self._toggle_help,
            "leave": self.left.emit,
            "lock": self.lock_requested.emit,
        }
        actions = {}
        for command in COMMANDS:
            action = QAction(command.text, self)
            action.setCheckable(command.checkable)
            action.setAutoRepeat(command.repeats)
            action.setShortcuts([QKeySequence(keys) for keys in command.keys])
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            if command.keys:
                shortcut = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
                action.setToolTip(f"{command.text} ({shortcut})")
            if command.icon:
                action.setIcon(icon(command.icon, ON_IMAGE))
            action.triggered.connect(lambda _=False, run=handlers[command.id]: run())
            self.addAction(action)
            actions[command.id] = action
        actions["wallpaper"].setVisible(wallpaper.supported())
        actions["next_monitor"].setVisible(len(QGuiApplication.screens()) > 1)
        return actions

    def _show_menu(self, position) -> None:
        groups: tuple[tuple[str, ...], ...] = (
            ("next", "previous", "jump", "autoplay"),
            ("fit", "fill", "actual", "rotate_right", "rotate_left"),
            ("columns_1", "columns_2", "columns_3", "backdrop"),
            ("save", "save_as", "copy", "open", "wallpaper"),
            ("info", "pin", "help"),
            ("fullscreen", "next_monitor"),
            ("reshuffle", "lock", "leave"),
        )
        menu = QMenu(self)
        for group in groups:
            menu.addActions([self._actions[name] for name in group])
            menu.addSeparator()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.canvas.restore_cursor()
        menu.popup(position)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if self._help.isVisible():
                self._toggle_help()
            elif self._fullscreen:
                self.fullscreen_requested.emit(False)
            else:
                self.left.emit()
        else:
            super().keyPressEvent(event)

    # --- moving --------------------------------------------------------------------------

    @property
    def _columns(self) -> int:
        return self._services.settings.columns

    def _next(self) -> None:
        self._advanced_by_timer = False
        self._engine.next(self._columns)

    def _previous(self) -> None:
        self._advanced_by_timer = False
        self._engine.previous(self._columns)

    def _skip(self, images: int) -> None:
        """Like next and previous, but stops at either end instead of reshuffling."""
        self._seek(self._engine.position + images)

    def _seek(self, position: int) -> None:
        self._advanced_by_timer = False
        self._engine.seek(position)

    def _ask_position(self) -> None:
        if not self._engine.ready:
            return
        total = self._engine.total
        number, accepted = QInputDialog.getInt(
            self, "Go to number", f"Image, 1 to {total:,}", self._engine.position + 1, 1, total
        )
        if accepted:
            self._seek(number - 1)

    def _retry(self) -> None:
        self._failure.hide()
        self.setFocus()
        self._engine.retry()

    # --- auto-play -----------------------------------------------------------------------

    def start_autoplay(self) -> None:
        self._actions["autoplay"].setChecked(True)
        self._autoplay_changed()

    @property
    def _playing(self) -> bool:
        return self._actions["autoplay"].isChecked()

    def _autoplay_changed(self) -> None:
        action = self._actions["autoplay"]
        action.setIcon(icon("pause" if self._playing else "play", ON_IMAGE))
        interval = self._services.settings.interval_seconds
        self.notice(f"Auto-play every {interval} s" if self._playing else "Auto-play stopped")
        self._schedule_autoplay()

    def _change_interval(self, step: int) -> None:
        low, high = RANGES["interval_seconds"]
        current = self._services.settings.interval_seconds
        step *= 5 if current + min(step, 0) >= 15 else 1
        seconds = min(max(current + step, low), high)
        self._set("interval_seconds", seconds)
        self.notice(f"Change every {seconds} s")

    def _schedule_autoplay(self) -> None:
        """Count down only while there is something to look at and nobody is examining it."""
        minimised = bool(self.window().windowState() & Qt.WindowState.WindowMinimized)
        waiting = not self._engine.ready or not all(self._settled) or self._failure.isVisible()
        if not self._playing or waiting or self.canvas.zoomed or minimised or self._finished:
            self._autoplay_timer.stop()
        elif not self._autoplay_timer.isActive():
            self._autoplay_timer.start(self._services.settings.interval_seconds * 1000)

    def _autoplay_step(self) -> None:
        self._advanced_by_timer = True
        self._engine.next(self._columns)

    def window_state_changed(self, fullscreen: bool, minimised: bool) -> None:
        """Called by the main window, which owns the fullscreen state."""
        self._fullscreen = fullscreen
        action = self._actions["fullscreen"]
        action.setChecked(fullscreen)
        action.setIcon(icon("leave_fullscreen" if fullscreen else "enter_fullscreen", ON_IMAGE))
        action.setText("Leave fullscreen" if fullscreen else "Fullscreen")
        self._inhibitor.set_active(
            self._services.settings.keep_awake and not minimised and not self._finished
        )
        self._schedule_autoplay()

    # --- what the engine reports (EngineListener) ----------------------------------------

    def session_started(self, session: SessionInfo) -> None:
        self._failure.hide()
        self._remember_progress()

    def position_changed(self, position: int, total: int) -> None:
        self._autoplay_timer.stop()
        crossfade = self._services.settings.crossfade
        self._fade_pending = crossfade == "always" or (
            crossfade == "auto" and self._advanced_by_timer
        )
        self._shown = [None] * len(self.canvas.cells)
        self._settled = [False] * len(self.canvas.cells)
        self._cancel_details()
        self._bottom.set_position(position, len(self.canvas.cells), total)
        self.setWindowTitle(f"{self._playlist.name}: {position + 1:,} of {total:,}")
        self._refresh()

    def items_changed(self) -> None:
        self._failure.hide()
        self._refresh()

    def notice(self, text: str) -> None:
        self._pill.setText(text)
        self._pill.adjustSize()
        self._place_overlays()
        self._pill.show()
        self._pill.raise_()
        self._pill_timer.start()

    def failed(self, message: str) -> None:
        self._autoplay_timer.stop()
        self._spinner_timer.stop()
        for index, cell in enumerate(self.canvas.cells):
            if cell.loading:
                self.canvas.show_nothing(index)
        self._failure.show_failure(message)
        self._place_overlays()

    def _remember_progress(self) -> None:
        """Keep the session id and position on the playlist, to resume and to show on its row."""
        store = self._services.store
        saved = store.playlist(self._playlist.id)
        session_id = self._engine.session_id
        if saved is None or session_id is None:
            return
        store.save_playlist(
            replace(
                saved,
                session_id=session_id,
                position=self._engine.position,
                total=self._engine.total,
            )
        )

    # --- showing images ------------------------------------------------------------------

    def _refresh(self) -> None:
        """Bring the cells and the loader's plan in line with the engine's position."""
        if self._engine.total == 0 or self._finished or not self._size_known:
            return
        position, total = self._engine.position, self._engine.total
        columns = len(self.canvas.cells)
        ahead = self._services.settings.prefetch
        if ahead:
            ahead = max(ahead, columns)
        for index in range(columns):
            if position + index >= total:
                self._settled[index] = True
                self.canvas.show_nothing(index)
            elif self._shown[index] is None:
                self._shown[index] = self._engine.item(position + index)
        nearby = [
            *range(position + columns, min(total, position + columns + ahead)),
            *range(position - 1, max(-1, position - 1 - PREFETCH_BEHIND * columns), -1),
        ]
        known = [item.url for spot in nearby if (item := self._engine.item(spot))]
        self._loader.plan([item.url for item in self._shown if item], known, self._spec)
        for index, item in enumerate(self._shown):
            if item and not self._settled[index]:
                self._show_if_ready(index, item)
        if not all(self._settled):
            if not self._spinner_timer.isActive():
                self._spinner_timer.start()
        self._update_details()
        self._schedule_autoplay()

    def _show_if_ready(self, index: int, item: Item) -> None:
        picture = self._loader.get(item.url, self._spec)
        if picture is None:
            return
        if self._fade_pending:
            self._fade_pending = False
            self.canvas.begin_fade()
        self._settled[index] = True
        self.canvas.show_picture(index, picture)

    def _image_ready(self, url: str) -> None:
        for index, item in enumerate(self._shown):
            if item is None or item.url != url:
                continue
            if self._settled[index]:
                picture = self._loader.get(url, self._spec)
                if picture and self.canvas.cells[index].picture:
                    self.canvas.replace_picture(index, picture)
            else:
                self._show_if_ready(index, item)
        self._update_details()
        self._schedule_autoplay()

    def _image_failed(self, url: str, error: Exception) -> None:
        for index, item in enumerate(self._shown):
            if item is None or item.url != url:
                continue
            if isinstance(error, ApiError) and error.is_gone:
                self._engine.library_updated(item)
                return
            if self.canvas.cells[index].picture is not None and self._settled[index]:
                continue  # only a sharper copy failed; keep what is there
            log.info("image could not be shown: %s", error)
            self._settled[index] = True
            self.canvas.show_message(index, f"{_LOAD_FAILED}\n\n{error}")
        self._update_details()
        self._schedule_autoplay()

    def _show_spinners(self) -> None:
        if self._failure.isVisible():
            return
        for index, settled in enumerate(self._settled):
            if not settled:
                self.canvas.show_loading(index)
        self._fade_pending = False

    def _viewport_settled(self) -> None:
        self._size_known = True
        self._update_spec()
        self._refresh()

    def _update_spec(self) -> None:
        width, height = self.canvas.decode_size()
        mode = self._services.settings.scale_mode
        blur = self._services.settings.backdrop == "blur"
        if mode == "actual":
            self._spec = DecodeSpec.original(ambient=blur)
        else:
            self._spec = DecodeSpec(width, height, cover=mode == "fill", ambient=blur)

    # --- detail for zooming --------------------------------------------------------------

    def _load_detail(self, index: int) -> None:
        item = self._shown[index] if index < len(self._shown) else None
        if item is None or index in self._detail_jobs:
            return

        def loaded(levels: list[QImage]) -> None:
            self._detail_jobs.pop(index, None)
            self.canvas.set_levels(index, levels)

        def failed(error: Exception) -> None:
            self._detail_jobs.pop(index, None)
            self.notice(f"Can't load the full size. {error}")

        self._detail_jobs[index] = self._loader.load_full_size(item.url, loaded, failed)

    def _cancel_details(self) -> None:
        for job in self._detail_jobs.values():
            job.cancel()
        self._detail_jobs.clear()

    # --- settings ------------------------------------------------------------------------

    def _set(self, name: str, value: object) -> None:
        self._services.change_settings(**{name: value})
        self._show_checks()

    def _set_scale(self, mode: str) -> None:
        self._set("scale_mode", mode)
        self.canvas.reset_view()

    def _toggle_backdrop(self) -> None:
        blurred = self._services.settings.backdrop == "blur"
        self._set("backdrop", "black" if blurred else "blur")

    def _apply_settings(self) -> None:
        settings = self._services.settings
        canvas = self.canvas
        canvas.enlarge_small = settings.enlarge_small
        canvas.blur_backdrop = settings.backdrop == "blur"
        canvas.wheel_zooms = settings.wheel == "zoom"
        canvas.left_goes_back = settings.click_left_goes_back
        if canvas.scale_mode != settings.scale_mode:
            canvas.set_scale_mode(settings.scale_mode)
        if len(canvas.cells) != settings.columns or not self._shown:
            self._cancel_details()
            canvas.set_columns(settings.columns)
            self._shown = [None] * settings.columns
            self._settled = [False] * settings.columns
        self._update_spec()
        self._bottom.set_interval(settings.interval_seconds)
        self._bottom.set_position(self._engine.position, settings.columns, self._engine.total)
        self._engine.set_lookahead(settings.prefetch + settings.columns)
        self._autoplay_timer.stop()
        self._show_checks()
        self._refresh()

    def _show_checks(self) -> None:
        settings = self._services.settings
        for count in (1, 2, 3):
            self._actions[f"columns_{count}"].setChecked(settings.columns == count)
        for mode in ("fit", "fill", "actual"):
            self._actions[mode].setChecked(settings.scale_mode == mode)
        self._actions["backdrop"].setChecked(settings.backdrop == "blur")

    # --- the current file ----------------------------------------------------------------

    def _with_original(self, use: Callable[[Item, bytes], None]) -> None:
        """Run ``use`` with the untouched file of the image under the pointer."""
        index = self.canvas.active
        item = self._shown[index] if index < len(self._shown) else None
        if item is None:
            return

        def loaded(data: bytes) -> None:
            try:
                use(item, data)
            except OSError as error:
                self.notice(f"That didn't work: {error.strerror or error}")

        self._loader.load_original(item.url, loaded, lambda error: self.notice(str(error)))

    def _save(self) -> None:
        chosen = self._services.settings.save_folder
        folder = Path(chosen) if chosen else default_folder()

        def store(item: Item, data: bytes) -> None:
            path, new = save_copy(data, folder, item.file_stem, file_extension(data))
            self.notice(f"Saved to {path}" if new else f"Already saved as {path.name}")

        self._with_original(store)

    def _save_as(self) -> None:
        def store(item: Item, data: bytes) -> None:
            suggestion = default_folder().parent / (item.file_stem + file_extension(data))
            path, _ = QFileDialog.getSaveFileName(self, "Save image", str(suggestion))
            if path:
                Path(path).write_bytes(data)
                self.notice(f"Saved to {path}")

        self._with_original(store)

    def _copy(self) -> None:
        def store(_: Item, data: bytes) -> None:
            QGuiApplication.clipboard().setImage(decode(data, None).image)
            self.notice("Image copied")

        self._with_original(store)

    def _open_externally(self) -> None:
        def store(item: Item, data: bytes) -> None:
            folder = paths.opened_dir()
            path, _ = save_copy(data, folder, item.file_stem, file_extension(data))
            subprocess.Popen(
                ["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )

        self._with_original(store)

    def _use_as_wallpaper(self) -> None:
        def store(_: Item, data: bytes) -> None:
            wallpaper.set_wallpaper(data, file_extension(data), paths.wallpaper_dir())
            self.notice("Set as wallpaper")

        self._with_original(store)

    # --- overlays ------------------------------------------------------------------------

    def _view_changed(self) -> None:
        self._update_details()
        self._schedule_autoplay()

    def _update_details(self) -> None:
        index = self.canvas.active
        if index >= len(self._shown):
            return
        item, picture = self._shown[index], self.canvas.cells[index].picture
        folders = dict.fromkeys(item.scope for item in self._shown if item)
        self._top.folder.setText(", ".join(folders))
        self._bottom.set_zoom(self.canvas.zoom_percent() if picture else None)
        position, columns = self._engine.position, len(self.canvas.cells)
        ahead = range(position + columns, position + columns + self._services.settings.prefetch)
        items = [self._engine.item(spot) for spot in ahead if spot < self._engine.total]
        self._bottom.ready.set_marks(
            [bool(item and self._loader.get(item.url, self._spec)) for item in items]
        )
        if self._info.isVisible():
            self._fill_info(item, picture)

    def _fill_info(self, item, picture) -> None:
        megapixels = picture.width * picture.height / 1e6 if picture else 0
        size = f"{picture.width} × {picture.height}" if picture else ""
        if megapixels >= 0.1:
            size += f" ({megapixels:.1f} MP)"
        self._info.set_values(
            Folder=item.scope if item else "",
            Size=size,
            Format=picture.format if picture else "",
            File=_file_size(picture.file_size) if picture else "",
            Image=f"{item.pos + 1:,} of {self._engine.total:,}, id {item.id}" if item else "",
            Zoom=f"{self.canvas.zoom_percent()}%" if picture else "",
        )
        self._place_overlays()

    def _toggle_info(self) -> None:
        self._info.setVisible(not self._info.isVisible())
        self._actions["info"].setChecked(self._info.isVisible())
        self._update_details()

    def _toggle_help(self) -> None:
        self._help.setVisible(not self._help.isVisible())
        self._actions["help"].setChecked(self._help.isVisible())
        self._place_overlays()
        self._help.raise_()

    def _pin_changed(self) -> None:
        if self._actions["pin"].isChecked():
            self._show_controls()
        else:
            self._hide_controls()

    def _pointer_moved(self, position: QPointF) -> None:
        near_edge = position.y() < _TOP_EDGE or position.y() > self.height() - _BOTTOM_EDGE
        if near_edge or self._top.isVisible():
            self._show_controls()
        else:
            self.canvas.restore_cursor()
            self._hud_timer.start()

    def _show_controls(self) -> None:
        self.canvas.restore_cursor()
        if not self._top.isVisible():
            self._top.show()
            self._bottom.show()
            self._place_overlays()
        self._hud_timer.start()

    def _hide_controls(self) -> None:
        if self._top.underMouse() or self._bottom.underMouse() or self._help.isVisible():
            self._hud_timer.start()
            return
        if not self._actions["pin"].isChecked():
            self._top.hide()
            self._bottom.hide()
            self._place_overlays()
        self.canvas.hide_cursor()

    def _place_overlays(self) -> None:
        width, height = self.width(), self.height()
        self._top.setGeometry(0, 0, width, self._top.sizeHint().height())
        bottom = self._bottom.sizeHint().height()
        self._bottom.setGeometry(0, height - bottom, width, bottom)
        controls = self._top.isVisible()
        self._info.adjustSize()
        top = (self._top.height() if controls else 0) + 14
        self._info.move(width - self._info.width() - 14, top)
        self._help.adjustSize()
        for panel in (self._help, self._failure):
            panel.move((width - panel.width()) // 2, max(0, (height - panel.height()) // 2))
        lift = bottom if controls else 0
        self._pill.move((width - self._pill.width()) // 2, height - lift - self._pill.height() - 24)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self.canvas.setGeometry(self.rect())
        self._place_overlays()


def _file_size(size: int) -> str:
    return f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{size / 1e3:.0f} kB"
