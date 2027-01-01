"""Settings. Everything applies at once, except the connection, which is saved and tested."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QScrollArea,
    QStackedWidget,
    QWidget,
)

from randpic.core.client import normalise_address
from randpic.core.models import Library, Media
from randpic.core.signing import MIN_SECRET_LENGTH
from randpic.services import Services
from randpic.storage import app_lock
from randpic.storage.settings import RANGES
from randpic.ui.saving import default_folder
from randpic.ui.widgets import (
    ChoiceBox,
    NumberBox,
    button,
    column,
    confirm,
    count_text,
    icon_button,
    label,
    row,
    set_role,
)


class _Section(QWidget):
    """Settings laid out as label, control and an optional line of help."""

    def __init__(self) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(24, 4, 12, 24)
        self._grid.setHorizontalSpacing(22)
        self._grid.setVerticalSpacing(7)
        self._grid.setColumnMinimumWidth(0, 170)
        self._grid.setColumnStretch(1, 1)
        self._next = 0

    def heading(self, text: str) -> None:
        if self._next:
            self._grid.setRowMinimumHeight(self._next, 14)
            self._next += 1
        self._add(label(text, "heading"), 0, 2)

    def field(
        self, text: str, control: QWidget, help_text: str = "", *, stretched: bool = False
    ) -> None:
        name = label(text)
        name.setBuddy(control)
        control.setAccessibleName(text)
        self._grid.addWidget(name, self._next, 0, Qt.AlignmentFlag.AlignVCenter)
        if stretched or isinstance(control, QLineEdit):
            self._grid.addWidget(control, self._next, 1)
        else:
            self._grid.addWidget(control, self._next, 1, Qt.AlignmentFlag.AlignLeft)
        self._next += 1
        self.help(help_text)

    def switch(
        self, text: str, value: bool, on_change: Callable[[bool], None], help_text: str = ""
    ) -> None:
        control = QCheckBox(text)
        control.setChecked(value)
        control.toggled.connect(on_change)
        self._add(control, 1, 1)
        self.help(help_text)

    def wide(self, content: QWidget) -> None:
        self._add(content, 1, 1)

    def finish(self) -> None:
        self._grid.setRowStretch(self._next, 1)

    def help(self, text: str) -> None:
        if text:
            self._add(label(text, "muted", wrap=True), 1, 1)
        self._grid.setRowMinimumHeight(self._next, 5)
        self._next += 1

    def _add(self, widget: QWidget, start: int, span: int) -> None:
        self._grid.addWidget(widget, self._next, start, 1, span)
        self._next += 1


class SettingsPage(QWidget):
    closed = pyqtSignal()
    was_reset = pyqtSignal()

    def __init__(self, services: Services) -> None:
        super().__init__()
        self._services = services
        self._sections = QListWidget()
        self._sections.setObjectName("sections")
        self._sections.setFixedWidth(180)
        self._sections.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._pages = QStackedWidget()
        self._sections.currentRowChanged.connect(self._pages.setCurrentIndex)
        back = icon_button("back", "Back to playlists (Esc)", self.closed.emit)
        header = row(back, label("Settings", "title"), None)
        content = QWidget()
        content.setLayout(column(header, row(self._sections, self._pages, spacing=0), spacing=20))
        content.setMaximumWidth(960)
        outer = row(None, content, None)
        outer.setStretch(1, 100)
        outer.setContentsMargins(28, 26, 28, 0)
        self.setLayout(outer)
        escape = QShortcut(QKeySequence("Esc"), self)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self.closed.emit)
        self.setFocusProxy(self._sections)

    def open(self) -> None:
        """Rebuild from the current settings, keeping the section that was open."""
        current = max(0, self._sections.currentRow())
        self._sections.clear()
        while self._pages.count():
            old = self._pages.widget(0)
            self._pages.removeWidget(old)
            old.deleteLater()
        for name, build in (
            ("Connection", self._connection),
            ("Viewing", self._viewing),
            ("Videos", self._videos),
            ("Mouse and keys", self._input),
            ("Fullscreen", self._fullscreen),
            ("Storage", self._storage),
            ("Privacy", self._privacy),
            ("Appearance", self._appearance),
        ):
            section = _Section()
            build(section)
            section.finish()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(section)
            scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self._sections.addItem(name)
            self._pages.addWidget(scroll)
        self._sections.setCurrentRow(current if self._services.configured else 0)

    def _set(self, name: str) -> Callable[[object], None]:
        return lambda value: self._services.change_settings(**{name: value})

    def _choice(self, name: str, choices: list[tuple[str, str]]) -> ChoiceBox:
        box = ChoiceBox(choices, getattr(self._services.settings, name))
        box.currentIndexChanged.connect(lambda _: self._set(name)(box.value()))
        return box

    def _number(self, name: str, suffix: str = "", zero: str = "") -> NumberBox:
        box = NumberBox(*RANGES[name], getattr(self._services.settings, name), suffix)
        if zero:
            box.setSpecialValueText(zero)
        box.setKeyboardTracking(False)
        box.valueChanged.connect(self._set(name))
        return box

    # --- connection ----------------------------------------------------------------------

    def _connection(self, section: _Section) -> None:
        section.heading("Server")
        self._address = QLineEdit(self._services.settings.server_address)
        self._address.setPlaceholderText("https://images.example.com")
        section.field("Address", self._address)

        self._secret = QLineEdit()
        self._secret.setEchoMode(QLineEdit.EchoMode.Password)
        if self._services.configured:
            self._secret.setPlaceholderText("Saved. Leave empty to keep it.")
        show = QCheckBox("Show")
        show.toggled.connect(
            lambda on: self._secret.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        secret_row = QWidget()
        secret_row.setLayout(row(self._secret, show, spacing=12))
        section.field(
            "Shared secret",
            secret_row,
            "What “imgserve genkey” printed. It is kept in your desktop keyring.",
            stretched=True,
        )
        self._secret.setAccessibleName("Shared secret")

        self._save = button("Save and test", self._save_connection, "primary")
        self._rescan = button("Rescan library", self._start_rescan)
        self._rescan.setToolTip("Ask the server to look for added and removed files")
        self._rescan.setEnabled(self._services.configured)
        buttons = QWidget()
        buttons.setLayout(row(self._save, self._rescan, None))
        section.wide(buttons)
        self._result = label("", "muted", wrap=True)
        section.wide(self._result)
        self._address.returnPressed.connect(self._save_connection)
        self._secret.returnPressed.connect(self._save_connection)

    def _report(self, text: str, error: bool = False) -> None:
        self._result.setText(text)
        set_role(self._result, "error" if error else "muted")

    def _save_connection(self) -> None:
        secret = self._secret.text().strip()
        try:
            address = normalise_address(self._address.text())
        except ValueError as error:
            self._report(str(error), error=True)
            return
        if not secret and not self._services.configured:
            self._report("Enter the shared secret.", error=True)
            return
        if secret and len(secret) < MIN_SECRET_LENGTH:
            self._report(
                f"The secret has at least {MIN_SECRET_LENGTH} characters. "
                "Copy all of what “imgserve genkey” printed.",
                error=True,
            )
            return
        self._address.setText(address)
        self._busy(True)
        self._report("Connecting…")

        def saved(persistent: bool) -> None:
            self._secret.clear()
            self._secret.setPlaceholderText("Saved. Leave empty to keep it.")
            self._test(
                ""
                if persistent
                else " Your desktop keyring isn't available, so you'll have to enter the secret "
                "again next time."
            )

        self._services.save_connection(address, secret, saved)

    def _test(self, remark: str) -> None:
        client = self._services.client
        if client is None:
            self._busy(False)
            self._report("The saved secret couldn't be read. Enter it again.", error=True)
            return

        def connected(library: Library) -> None:
            self._busy(False)
            folders = count_text(len(library.folders_in()), "folder")
            if nested := len(library.scopes) - len(library.folders_in()):
                folders += f" with {count_text(nested, 'subfolder')}"
            files = Media.IMAGE.count(library.total(Media.IMAGE))
            if library.supports_videos:
                files += f", {Media.VIDEO.count(library.total(Media.VIDEO))}"
            elif library.scopes:
                files += ". Videos need imgserve 1.2 on the server"
            scanning = " The server is scanning." if library.scanning else ""
            self._report(f"Connected. {folders}, {files}.{scanning}{remark}")

        def failed(error: Exception) -> None:
            self._busy(False)
            self._report(f"Saved, but the test failed. {error}{remark}", error=True)

        self._services.tasks.submit(lambda _: client.library(), connected, failed)

    def _start_rescan(self) -> None:
        client = self._services.client
        if client is None or not confirm(
            self,
            "Rescan the library?",
            "The server looks for added and removed files. Playlists you were in the middle of "
            "are reshuffled the next time you play them.",
            "Rescan",
        ):
            return
        self._busy(True)

        def started(_: None) -> None:
            self._busy(False)
            self._report("The rescan started. It continues on the server.")

        def failed(error: Exception) -> None:
            self._busy(False)
            self._report(str(error), error=True)

        self._services.tasks.submit(lambda _: client.rescan(), started, failed)

    def _busy(self, busy: bool) -> None:
        self._save.setEnabled(not busy)
        self._rescan.setEnabled(not busy and self._services.configured)

    # --- the rest ------------------------------------------------------------------------

    def _viewing(self, section: _Section) -> None:
        settings = self._services.settings
        section.heading("Layout")
        layouts = [("1", "One at a time"), ("2", "Two side by side"), ("3", "Three side by side")]
        columns = ChoiceBox(layouts, str(settings.columns))
        columns.currentIndexChanged.connect(lambda _: self._set("columns")(int(columns.value())))
        section.field("Show", columns, "Side by side suits portrait photos on a wide monitor.")
        scales = [("fit", "Fit"), ("fill", "Fill, cropping the edges"), ("actual", "Actual size")]
        section.field("Size", self._choice("scale_mode", scales))
        section.switch("Enlarge small images", settings.enlarge_small, self._set("enlarge_small"))
        backdrops = [("black", "Black"), ("blur", "Blurred copy of the image")]
        section.field("Around the image", self._choice("backdrop", backdrops))

        section.heading("Auto-play")
        section.field("Change every", self._number("interval_seconds", " s"))
        fades = [("off", "Never"), ("auto", "During auto-play"), ("always", "Always")]
        section.field("Crossfade", self._choice("crossfade", fades))

        section.heading("Loading ahead")
        section.field(
            "Items ahead",
            self._number("prefetch", zero="Off"),
            "How far to look ahead for images to have ready.",
        )

    def _videos(self, section: _Section) -> None:
        settings = self._services.settings
        section.heading("Playing")
        section.switch("Play automatically", settings.video_start, self._set("video_start"))
        section.switch(
            "Start without sound",
            settings.video_muted,
            self._set("video_muted"),
            "Applies when a playlist is opened. Press M during a video to turn the sound on.",
        )
        ends = [("loop", "Repeat it"), ("next", "Go on"), ("stop", "Stop")]
        section.field("When a video ends", self._choice("video_end", ends))
        turns = [("end", "Play videos to their end"), ("interval", "Go on after the same time")]
        section.field("During auto-play", self._choice("video_autoplay", turns))
        section.field("Skip by", self._number("video_skip_seconds", " s"))

        section.heading("Performance")
        section.field(
            "Videos ahead",
            self._number("video_prefetch", zero="Off"),
            "How many upcoming videos to load the first 4 MB of, so they start at once.",
        )
        section.switch(
            "Decode with the graphics card",
            settings.video_hardware,
            self._set("video_hardware"),
            "Turn this off if videos show wrong colours or stripes.",
        )

    def _input(self, section: _Section) -> None:
        settings = self._services.settings
        section.heading("On images")
        clicks = [("navigate", "Next and previous"), ("none", "Nothing")]
        section.field("Click", self._choice("click", clicks))
        section.switch(
            "Clicking the left side goes back",
            settings.click_left_goes_back,
            self._set("click_left_goes_back"),
        )
        wheels = [("navigate", "Next and previous"), ("zoom", "Zoom"), ("none", "Nothing")]
        section.field("Wheel", self._choice("wheel", wheels), "Ctrl and the wheel always zoom.")

        section.heading("On videos")
        video_clicks = [
            ("pause", "Play or pause"), ("navigate", "Next and previous"), ("none", "Nothing"),
        ]  # fmt: skip
        section.field(
            "Click",
            self._choice("video_click", video_clicks),
            "Unless clicking goes to the next one, a double-click switches fullscreen.",
        )
        video_wheels = [
            ("same", "The same as on images"), ("volume", "Volume"), ("seek", "Skip 5 seconds"),
        ]  # fmt: skip
        section.field("Wheel", self._choice("video_wheel", video_wheels))

        section.heading("Keys")
        section.switch(
            "Press Esc twice to leave a playlist",
            settings.esc_twice,
            self._set("esc_twice"),
            "To switch off mouse and keys for a while, press Ctrl+K during a slideshow.",
        )

    def _fullscreen(self, section: _Section) -> None:
        settings = self._services.settings
        section.heading("Fullscreen")
        section.switch(
            "Start playlists in fullscreen",
            settings.start_fullscreen,
            self._set("start_fullscreen"),
        )
        screens = QGuiApplication.screens()
        monitors = [("", "The one the window is on")]
        monitors += [
            (s.name(), f"{s.name()} ({s.size().width()} × {s.size().height()})") for s in screens
        ]
        if settings.monitor and settings.monitor not in [screen.name() for screen in screens]:
            monitors.append((settings.monitor, f"{settings.monitor} (not connected)"))
        section.field("Monitor", self._choice("monitor", monitors))
        section.switch(
            "Keep the screen on during a slideshow",
            settings.keep_awake,
            self._set("keep_awake"),
        )

    def _storage(self, section: _Section) -> None:
        settings = self._services.settings
        section.heading("Saved files")
        folder = Path(settings.save_folder) if settings.save_folder else default_folder()
        where = label(str(folder), wrap=True)

        def choose() -> None:
            chosen = QFileDialog.getExistingDirectory(self, "Save in", where.text())
            if chosen:
                where.setText(chosen)
                self._services.change_settings(save_folder=chosen)

        place = QWidget()
        line = row(where, button("Change", choose), spacing=12)
        line.setStretch(0, 1)
        place.setLayout(line)
        section.field("Folder", place, stretched=True)

        section.heading("Image cache")
        limit = self._number("disk_cache_mb", " MB", zero="Off")
        limit.setSingleStep(256)
        section.field(
            "Use up to",
            limit,
            "Images already downloaded are kept here, so going back or resuming is instant. "
            "Videos are never kept on disk.",
        )
        used = label("", "muted")
        clear = button("Empty cache", lambda: refresh(clear_first=True))
        current = QWidget()
        current.setLayout(row(used, clear, None, spacing=12))
        section.field("In use", current)
        disk = self._services.disk

        def measure(clear_first: bool) -> int:
            if clear_first:
                disk.clear()
            return disk.size()

        def refresh(clear_first: bool = False) -> None:
            def show(size: int) -> None:
                used.setText(f"{size / 1024 / 1024:,.0f} MB")

            self._cache_job = self._services.tasks.submit(lambda _: measure(clear_first), show)
            used.destroyed.connect(self._cache_job.cancel)

        refresh()

    def _privacy(self, section: _Section) -> None:
        settings = self._services.settings
        section.heading("Locking")
        section.field(
            "Lock after minimising for",
            self._number("auto_lock_minutes", " min", zero="Never"),
        )
        section.switch(
            "Lock when the desktop locks or suspends",
            settings.lock_with_desktop,
            self._set("lock_with_desktop"),
        )

        section.heading("App password")
        fields = [QLineEdit(), QLineEdit(), QLineEdit()]
        for field, text in zip(
            fields, ("Current password", "New password", "New password again"), strict=True
        ):
            field.setEchoMode(QLineEdit.EchoMode.Password)
            section.field(text, field)
        message = label("", "muted", wrap=True)
        change = button("Change password", lambda: self._change_password(fields, message, change))
        actions = QWidget()
        actions.setLayout(row(change, None))
        section.wide(actions)
        section.wide(message)

        section.heading("Reset")
        erase = QWidget()
        erase.setLayout(row(button("Erase everything", self._reset, "danger"), None))
        section.wide(erase)
        section.help(
            "Removes the connection, playlists, password and stored images from this computer. "
            "Nothing changes on the server."
        )

    def _change_password(self, fields: list[QLineEdit], message, change) -> None:
        current, new, again = (field.text() for field in fields)
        state = self._services.store.config.lock
        problem = ""
        if state is None or app_lock.seconds_until_allowed(state) > 0:
            problem = "Too many wrong passwords. Wait a moment and try again."
        elif len(new) < app_lock.MIN_PASSWORD_LENGTH:
            problem = f"Use at least {app_lock.MIN_PASSWORD_LENGTH} characters."
        elif new != again:
            problem = "The two new passwords don't match."
        if problem or state is None:
            message.setText(problem)
            set_role(message, "error")
            return
        change.setEnabled(False)

        def work(_: object) -> tuple[bool, app_lock.LockState]:
            accepted, updated = app_lock.attempt(state, current)
            return accepted, app_lock.create(new) if accepted else updated

        def done(result: tuple[bool, app_lock.LockState]) -> None:
            accepted, updated = result
            self._services.store.update(lock=updated)
            change.setEnabled(True)
            message.setText(
                "Password changed." if accepted else "The current password isn't right."
            )
            set_role(message, "muted" if accepted else "error")
            for field in fields if accepted else fields[:1]:
                field.clear()

        self._services.tasks.submit(work, done)

    def _reset(self) -> None:
        if confirm(
            self,
            "Erase everything?",
            "This removes the server connection, all playlists, your password and stored images "
            "from this computer. Nothing changes on the server.",
            "Erase everything",
        ):
            self._services.erase_everything()
            self.was_reset.emit()

    def _appearance(self, section: _Section) -> None:
        section.heading("Appearance")
        themes = [("system", "Follow the desktop"), ("light", "Light"), ("dark", "Dark")]
        section.field("Theme", self._choice("theme", themes))
