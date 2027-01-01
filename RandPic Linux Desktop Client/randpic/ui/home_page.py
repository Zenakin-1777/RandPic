"""The list of playlists."""

from __future__ import annotations

import uuid
from dataclasses import replace

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QKeySequence, QMouseEvent, QShortcut
from PyQt6.QtWidgets import (
    QFrame,
    QMenu,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from randpic import APP_NAME
from randpic.core.models import Playlist
from randpic.services import Services
from randpic.ui.widgets import button, centered, column, confirm, icon_button, label, row


class PlaylistRow(QFrame):
    play = pyqtSignal(str, bool)  # playlist id, reshuffle
    edit = pyqtSignal(str)
    duplicate = pyqtSignal(str)
    delete = pyqtSignal(str)

    def __init__(self, playlist: Playlist) -> None:
        super().__init__()
        self._id = playlist.id
        self.setProperty("role", "row")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(f"Play {playlist.name}")

        summary = label(playlist.describe(), "muted", wrap=True)
        texts = column(label(playlist.name, "name", wrap=True), summary, spacing=3)
        resumable = playlist.session_id is not None
        if resumable and playlist.total:
            progress = QProgressBar()
            progress.setTextVisible(False)
            progress.setRange(0, playlist.total)
            progress.setValue(playlist.position + 1)
            progress.setFixedWidth(180)
            place = f"Stopped at {playlist.position + 1:,} of {playlist.total:,}"
            texts.addSpacing(4)
            texts.addLayout(row(progress, label(place, "muted"), None, spacing=10))

        start = button(
            "Resume" if resumable else "Play", lambda: self.play.emit(self._id, False), "primary"
        )
        more = icon_button("more", "More actions")
        self._menu = QMenu(more)
        if resumable:
            self._menu.addAction("Start over, reshuffled", lambda: self.play.emit(self._id, True))
            self._menu.addSeparator()
        self._menu.addAction("Edit", lambda: self.edit.emit(self._id))
        self._menu.addAction("Duplicate", lambda: self.duplicate.emit(self._id))
        self._menu.addAction("Delete", lambda: self.delete.emit(self._id))
        more.setMenu(self._menu)
        more.setPopupMode(more.ToolButtonPopupMode.InstantPopup)

        content = row(spacing=12)
        content.setContentsMargins(14, 16, 8, 16)
        content.addLayout(texts, 1)
        content.addWidget(start)
        content.addWidget(more)
        self.setLayout(content)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.play.emit(self._id, False)

    def contextMenuEvent(self, event) -> None:
        self._menu.popup(event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        match event.key():
            case Qt.Key.Key_Return | Qt.Key.Key_Enter | Qt.Key.Key_Space:
                self.play.emit(self._id, False)
            case Qt.Key.Key_Delete:
                self.delete.emit(self._id)
            case Qt.Key.Key_F2 | Qt.Key.Key_E:
                self.edit.emit(self._id)
            case Qt.Key.Key_Down:
                self._go(1)
            case Qt.Key.Key_Up:
                self._go(-1)
            case _:
                super().keyPressEvent(event)

    def _go(self, step: int) -> None:
        rows = self.parentWidget().findChildren(PlaylistRow) if self.parentWidget() else []
        index = rows.index(self) + step
        if 0 <= index < len(rows):
            rows[index].setFocus(Qt.FocusReason.TabFocusReason)


class HomePage(QWidget):
    play = pyqtSignal(str, bool)
    edit = pyqtSignal(str)  # playlist id, or empty for a new one
    open_settings = pyqtSignal()
    lock = pyqtSignal()

    def __init__(self, services: Services) -> None:
        super().__init__()
        self._services = services

        self._new = button("New playlist", lambda: self.edit.emit(""))
        header = row(
            label("Playlists", "title"),
            None,
            self._new,
            icon_button("settings", "Settings (Ctrl+,)", self.open_settings.emit),
            icon_button("lock", "Lock (Ctrl+L)", self.lock.emit),
        )
        self._list = QVBoxLayout()
        self._list.setSpacing(0)
        content = QWidget()
        layout = column(header, spacing=20)
        layout.setContentsMargins(0, 30, 0, 30)
        layout.addLayout(self._list)
        layout.addStretch(1)
        content.setLayout(layout)

        inner = QWidget()
        inner.setLayout(centered(content))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setLayout(column(scroll))

        for number in range(1, 10):
            shortcut = QShortcut(QKeySequence(str(number)), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda index=number - 1: self._play_nth(index))
        new = QShortcut(QKeySequence("Ctrl+N"), self)
        new.activated.connect(self._new.click)

    def refresh(self, connecting: bool = False) -> None:
        while (entry := self._list.takeAt(0)) is not None:
            if widget := entry.widget():
                widget.hide()
                widget.deleteLater()
        configured = self._services.configured
        self._new.setEnabled(configured)
        if connecting:
            self._list.addWidget(label("Opening your keyring…", "muted"))
            return
        if not configured and self._services.settings.server_address:
            self._show_empty(
                "Enter the shared secret again",
                "It couldn't be read from your keyring. Your playlists are still here.",
                "Open connection settings",
                self.open_settings.emit,
            )
            return
        if not configured:
            self._show_empty(
                "Connect to your server",
                f"{APP_NAME} needs the address of your imgserve server and its shared secret.",
                "Open connection settings",
                self.open_settings.emit,
            )
            return
        config = self._services.store.config
        if not config.playlists:
            self._show_empty(
                "No playlists yet",
                "A playlist is images and videos from folders on your server, shuffled together.",
                "Create a playlist",
                lambda: self.edit.emit(""),
            )
            return
        rows = {}
        for playlist in config.playlists:
            entry_row = PlaylistRow(playlist)
            entry_row.play.connect(self.play)
            entry_row.edit.connect(self.edit)
            entry_row.duplicate.connect(self._duplicate)
            entry_row.delete.connect(self._delete)
            self._list.addWidget(entry_row)
            rows[playlist.id] = entry_row
        rows.get(config.last_playlist_id, next(iter(rows.values()))).setFocus()

    def _show_empty(self, title: str, text: str, action: str, on_click) -> None:
        panel = QWidget()
        start = button(action, on_click, "primary")
        layout = column(
            label(title, "heading"), label(text, "muted", wrap=True), row(start, None), spacing=10
        )
        layout.setContentsMargins(0, 24, 0, 0)
        panel.setLayout(layout)
        self._list.addWidget(panel)
        start.setFocus()

    def _play_nth(self, index: int) -> None:
        playlists = self._services.store.config.playlists
        if self._services.configured and index < len(playlists):
            self.play.emit(playlists[index].id, False)

    def _duplicate(self, playlist_id: str) -> None:
        playlist = self._services.store.playlist(playlist_id)
        if playlist:
            copy = replace(
                playlist.without_session(), id=uuid.uuid4().hex, name=f"{playlist.name} (copy)"
            )
            self._services.store.save_playlist(copy)
            self.refresh()

    def _delete(self, playlist_id: str) -> None:
        playlist = self._services.store.playlist(playlist_id)
        if playlist and confirm(
            self,
            f"Delete “{playlist.name}”?",
            "The files stay on your server.",
            "Delete",
        ):
            self._services.store.delete_playlist(playlist_id)
            self.refresh()
