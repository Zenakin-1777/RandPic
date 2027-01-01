"""Creating and editing a playlist: which folders, and which part of each."""

from __future__ import annotations

from dataclasses import replace

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QMouseEvent, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox,
    QFrame,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from randpic.core.models import MAX_SOURCES, Library, Playlist, Scope, Source, pages_for
from randpic.services import Services
from randpic.ui.widgets import (
    NumberBox,
    button,
    centered,
    column,
    count_text,
    icon_button,
    label,
    row,
)


class FolderRow(QFrame):
    """One server folder, with its page range once it is ticked."""

    changed = pyqtSignal()

    def __init__(self, scope: Scope, page_size: int, source: Source | None) -> None:
        super().__init__()
        self.scope = scope
        self._page_size = page_size
        self._pages = max(scope.pages, pages_for(scope.count, page_size))
        self.setProperty("role", "row")

        self.check = QCheckBox(scope.name.replace("&", "&&"))
        self.check.setChecked(source is not None)
        self.check.setEnabled(scope.count > 0)
        head = row(self.check, None, label(count_text(scope.count, "image"), "muted"))

        start = min(source.start_page, self._pages - 1) if source else 0
        length = source.page_count if source else None
        self._start = NumberBox(1, self._pages, start + 1)
        self._start.setAccessibleName("First page")
        self._to_end = QCheckBox("Continue to the end")
        self._to_end.setChecked(length is None)
        self._length = NumberBox(1, self._pages - start, length or 1)
        self._length.setAccessibleName("Number of pages")
        self._estimate = label("", "muted")
        self._length_label = label("for")
        self._length_unit = label("pages")

        self._range = QWidget()
        controls = row(
            label("Start at page"),
            self._start,
            label(f"of {self._pages:,}", "muted"),
            self._to_end,
            self._length_label,
            self._length,
            self._length_unit,
            None,
            self._estimate,
            spacing=10,
        )
        controls.setContentsMargins(26, 2, 0, 4)
        self._range.setLayout(controls)

        layout = column(head, self._range, spacing=6)
        layout.setContentsMargins(4, 11, 12, 11)
        self.setLayout(layout)

        self.check.toggled.connect(self._refresh)
        self._start.valueChanged.connect(self._refresh)
        self._to_end.toggled.connect(self._refresh)
        self._length.valueChanged.connect(self._refresh)
        self._refresh()

    @property
    def source(self) -> Source | None:
        if not self.check.isChecked():
            return None
        start = self._start.value() - 1
        return Source(
            self.scope.name, start, None if self._to_end.isChecked() else self._length.value()
        )

    @property
    def images(self) -> int:
        return self.source.estimate(self.scope.count, self._page_size) if self.source else 0

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """The whole first line works as the tick box, which is a small target on its own."""
        if event.button() is Qt.MouseButton.LeftButton and event.pos().y() < self._range.y():
            self.check.click()

    def _refresh(self) -> None:
        self._range.setVisible(self.check.isChecked() and self._pages > 1)
        self._length.setMaximum(self._pages - self._start.value() + 1)
        partial = not self._to_end.isChecked()
        for widget in (self._length_label, self._length, self._length_unit):
            widget.setVisible(partial)
        whole = self.images == self.scope.count
        self._estimate.setText("" if whole else f"About {self.images:,} images")
        self.changed.emit()


class MissingRow(QFrame):
    """A saved folder that is no longer on the server."""

    removed = pyqtSignal(object)

    def __init__(self, source: Source) -> None:
        super().__init__()
        self.source = source
        self.setProperty("role", "row")
        text = label(f"{source.scope} is no longer on the server.", "error", wrap=True)
        layout = row(text, button("Remove", lambda: self.removed.emit(self)))
        layout.setStretch(0, 1)
        layout.setContentsMargins(4, 9, 12, 9)
        self.setLayout(layout)


class EditorPage(QWidget):
    saved = pyqtSignal()
    cancelled = pyqtSignal()

    def __init__(self, services: Services) -> None:
        super().__init__()
        self._services = services
        self._original: Playlist | None = None
        self._folders: list[FolderRow] = []
        self._missing: list[MissingRow] = []
        self._request = 0

        self._title = label("", "title")
        header = row(
            icon_button("back", "Back to playlists (Esc)", self.cancelled.emit), self._title, None
        )
        self._name = QLineEdit()
        self._name.setPlaceholderText("Name")
        self._name.setAccessibleName("Playlist name")
        self._name.setMaxLength(100)
        self._name.textChanged.connect(self._validate)
        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Find a folder")
        self._filter.setClearButtonEnabled(True)
        self._filter.setMaximumWidth(240)
        self._filter.textChanged.connect(self._apply_filter)
        self._status = label("", "muted", wrap=True)
        self._retry = button("Try again", self._load_folders)
        self._list = QVBoxLayout()
        self._list.setSpacing(0)

        content = QWidget()
        layout = column(
            self._name,
            row(label("Folders", "heading"), None, self._filter),
            self._status,
            row(self._retry, None),
            self._list,
            spacing=14,
        )
        layout.setContentsMargins(0, 4, 0, 24)
        layout.addStretch(1)
        content.setLayout(layout)
        inner = QWidget()
        inner.setLayout(centered(content))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._summary = label("", "muted")
        self._save = button("Save playlist", self._store, "primary")
        top, bottom = QWidget(), QWidget()
        header.setContentsMargins(0, 26, 0, 10)
        top.setLayout(header)
        footer = row(
            self._summary, None, button("Cancel", self.cancelled.emit), self._save, spacing=10
        )
        footer.setContentsMargins(0, 12, 0, 18)
        bottom.setLayout(footer)
        self.setLayout(column(centered(top), scroll, centered(bottom), spacing=0))
        self.setFocusProxy(self._name)
        for keys, handler in (("Esc", self.cancelled.emit), ("Ctrl+S", self._save.click)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(handler)

    def open(self, playlist: Playlist | None) -> None:
        self._original = playlist
        self._title.setText("Edit playlist" if playlist else "New playlist")
        self._name.setText(playlist.name if playlist else "")
        self._filter.clear()
        self._load_folders()

    # --- folders -------------------------------------------------------------------------

    def _load_folders(self) -> None:
        client = self._services.client
        if client is None:
            return
        self._clear()
        self._retry.hide()
        self._status.setText("Loading folders…")
        self._status.show()
        self._request += 1
        request = self._request

        def loaded(library: Library) -> None:
            if request == self._request:
                self._show_folders(library)

        def failed(error: Exception) -> None:
            if request == self._request:
                self._status.setText(str(error))
                self._retry.show()

        self._services.tasks.submit(lambda _: client.library(), loaded, failed)

    def _clear(self) -> None:
        for widget in (*self._folders, *self._missing):
            widget.hide()
            widget.deleteLater()
        self._folders, self._missing = [], []
        self._validate()

    def _show_folders(self, library: Library) -> None:
        self._status.setVisible(not library.scopes)
        self._status.setText(
            "The server is still scanning its folders. Try again in a moment."
            if library.scanning
            else "The server has no folders with images yet."
        )
        self._retry.setVisible(not library.scopes)
        chosen = (
            {source.scope: source for source in self._original.sources} if self._original else {}
        )
        names = {scope.name for scope in library.scopes}
        for source in chosen.values():
            if source.scope not in names:
                missing = MissingRow(source)
                missing.removed.connect(self._remove_missing)
                self._missing.append(missing)
                self._list.addWidget(missing)
        for scope in sorted(library.scopes, key=lambda s: s.name.casefold()):
            folder = FolderRow(scope, library.page_size, chosen.get(scope.name))
            folder.changed.connect(self._validate)
            self._folders.append(folder)
            self._list.addWidget(folder)
        self._filter.setVisible(len(self._folders) > 8)
        self._apply_filter()
        self._validate()

    def _remove_missing(self, missing: MissingRow) -> None:
        self._missing.remove(missing)
        missing.hide()
        missing.deleteLater()
        self._validate()

    def _apply_filter(self) -> None:
        wanted = self._filter.text().strip().casefold()
        for folder in self._folders:
            # Ticked folders stay in view so the selection is never hidden.
            folder.setVisible(wanted in folder.scope.name.casefold() or folder.check.isChecked())

    # --- saving --------------------------------------------------------------------------

    def _sources(self) -> tuple[Source, ...]:
        return tuple(folder.source for folder in self._folders if folder.source)

    def _validate(self) -> None:
        sources = self._sources()
        if self._missing:
            text = "Remove the missing folders to save."
        elif not sources:
            text = "Tick at least one folder."
        elif len(sources) > MAX_SOURCES:
            text = (
                f"A playlist can hold {MAX_SOURCES} folders. Untick {len(sources) - MAX_SOURCES}."
            )
        else:
            images = sum(folder.images for folder in self._folders)
            text = f"{count_text(len(sources), 'folder')}, about {count_text(images, 'image')}"
        self._summary.setText(text)
        self._save.setEnabled(
            bool(self._name.text().strip())
            and 1 <= len(sources) <= MAX_SOURCES
            and not self._missing
        )

    def _store(self) -> None:
        name, sources = self._name.text().strip(), self._sources()
        if self._original is None:
            playlist = Playlist(name, sources)
        else:
            playlist = replace(self._original, name=name, sources=sources)
            if sources != self._original.sources:
                # The remembered order was made from other folders.
                playlist = playlist.without_session()
        self._services.store.save_playlist(playlist)
        self.saved.emit()
