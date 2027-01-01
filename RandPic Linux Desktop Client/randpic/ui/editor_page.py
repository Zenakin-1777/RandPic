"""Creating and editing a playlist: which images and videos of which folders."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QKeySequence, QMouseEvent, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from randpic.core.models import (
    Library,
    Media,
    Playlist,
    Scope,
    Source,
    folder_text,
    tree_order,
)
from randpic.core.selection import Selection
from randpic.services import Services
from randpic.ui import theme
from randpic.ui.icons import icon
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

_BOX_WIDTH = 130
_INDENT = 26
_ROWS_AT_ONCE = 100  # each row is a dozen widgets, and a library can have thousands of folders


class MediaChoice(QObject):
    """The images, or the videos, of one folder: a tick box and the page range that goes with it."""

    changed = pyqtSignal()

    def __init__(self, scope: Scope, media: Media, page_size: int, selection: Selection) -> None:
        super().__init__()
        pool = scope.pool(media)
        assert pool is not None
        self.media = media
        self._scope = scope.name
        self._pool = pool
        self._page_size = page_size
        self._pages = max(1, pool.pages)
        self._selection = selection

        self.check = QCheckBox(media.count(pool.count))
        self.check.setAccessibleName(f"{folder_text(scope.name)}, {media.count(pool.count)}")

        source = selection.get(scope.name, media)
        start = min(source.start_page, self._pages - 1) if source else 0
        length = source.page_count if source else None
        self.start = NumberBox(1, self._pages, start + 1)
        self.start.setAccessibleName(f"First page of {media.value}s")
        self.to_end = QCheckBox("Continue to the end")
        self.to_end.setChecked(length is None)
        self.length = NumberBox(1, self._pages - start, length or 1)
        self.length.setAccessibleName(f"Number of pages of {media.value}s")
        self._length_label = label("for")
        self._length_unit = label("pages")
        self._estimate = label("", "muted")

        title = label(f"{media.value.capitalize()}s from page")
        title.setMinimumWidth(title.fontMetrics().horizontalAdvance("Images from page") + 12)
        self.range = QWidget()
        controls = row(
            title,
            self.start,
            label(f"of {self._pages:,}", "muted"),
            self.to_end,
            self._length_label,
            self.length,
            self._length_unit,
            None,
            self._estimate,
            spacing=10,
        )
        controls.setContentsMargins(0, 2, 0, 4)
        self.range.setLayout(controls)

        self.refresh()
        self.check.clicked.connect(self._store)
        self.start.valueChanged.connect(self._store)
        self.to_end.toggled.connect(self._store)
        self.length.valueChanged.connect(self._store)

    def _store(self) -> None:
        """Pass what the controls say on to the selection."""
        self.length.setMaximum(self._pages - self.start.value() + 1)
        if self.check.isChecked():
            length = None if self.to_end.isChecked() else self.length.value()
            source = Source(self._scope, self.start.value() - 1, length, self.media)
            self._selection.put(source)
        else:
            self._selection.remove(self._scope, self.media)
        self.changed.emit()

    def refresh(self) -> None:
        """Show what the selection says. A folder around this one may include it already."""
        source = self._selection.get(self._scope, self.media)
        cover = self._selection.covered_by(self._scope, self.media)
        self.check.setChecked(source is not None or cover is not None)
        self.check.setEnabled(cover is None)
        self.check.setToolTip(f"Included in {folder_text(cover)}" if cover else "")
        self.range.setVisible(source is not None and cover is None and self._pages > 1)
        partial = not self.to_end.isChecked()
        for widget in (self._length_label, self.length, self._length_unit):
            widget.setVisible(partial)
        files = source.estimate(self._pool.count, self._page_size) if source else 0
        whole = files == self._pool.count
        self._estimate.setText("" if whole else f"About {self.media.count(files)}")


class FolderRow(QFrame):
    """One server folder. Its images and its videos are chosen separately.

    Folders inside it are listed below it, once they are asked for.
    """

    changed = pyqtSignal()

    def __init__(self, scope: Scope, library: Library, selection: Selection, *, full: bool) -> None:
        super().__init__()
        self.scope = scope
        self.choices: dict[Media, MediaChoice] = {}
        self.inside: FolderList | None = None
        self._library = library
        self._selection = selection

        self._line = QFrame()
        self._line.setProperty("role", "row")
        self.expander = icon_button("expand", "", self.toggle)
        folders = library.folders_in(scope.name)
        # In search results a folder stands for itself, wherever it is.
        self._nested = bool(folders) and not full
        if not self._nested:
            self.expander.setEnabled(False)
            self.expander.setIcon(QIcon())
        name = label(folder_text(scope.name) if full else scope.title)
        name.setToolTip(folder_text(scope.name))
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._note = label("", "muted")
        boxes = QHBoxLayout()
        boxes.setSpacing(18)
        heading = row(self.expander, name, self._note, boxes, spacing=6)
        heading.setStretch(1, 1)
        heading.insertSpacing(3, 12)
        details = column(spacing=6)
        details.setContentsMargins(40, 0, 0, 0)
        for media in Media:
            pool = scope.pool(media)
            if pool is None or not pool.count:
                gap = QWidget()  # lines the boxes of all folders up
                gap.setFixedWidth(_BOX_WIDTH)
                boxes.addWidget(gap)
                continue
            choice = MediaChoice(scope, media, library.page_size, selection)
            choice.check.setMinimumWidth(_BOX_WIDTH)
            choice.changed.connect(self.changed)
            self.choices[media] = choice
            boxes.addWidget(choice.check)
            details.addWidget(choice.range)
        if not self.choices:
            self._note.setText("Empty")
        layout = column(heading, details, spacing=6)
        layout.setContentsMargins(4, 8, 12, 8)
        self._line.setLayout(layout)
        self.setLayout(column(self._line, spacing=0))
        self._show_expander()

    def toggle(self) -> None:
        self.expand(self.inside is None or self.inside.isHidden())

    def expand(self, wanted: bool = True) -> None:
        if not self._nested:
            return
        if wanted and self.inside is None:
            folders = self._library.folders_in(self.scope.name)
            self.inside = FolderList(folders, self._library, self._selection)
            self.inside.setContentsMargins(_INDENT, 0, 0, 0)
            self.inside.changed.connect(self.changed)
            layout = self.layout()
            assert layout is not None
            layout.addWidget(self.inside)
        if self.inside:
            self.inside.setVisible(wanted)
        self._show_expander()

    def _show_expander(self) -> None:
        if self._nested:
            is_open = self.inside is not None and not self.inside.isHidden()
            text = f"{'Hide' if is_open else 'Show'} the folders in {self.scope.title}"
            self.expander.setIcon(icon("collapse" if is_open else "expand", theme.colors().text))
            self.expander.setToolTip(text)
            self.expander.setAccessibleName(text)
        self._show_note()

    def _show_note(self) -> None:
        if self.choices:
            hidden = self.inside is None or self.inside.isHidden()
            count = self._selection.chosen_inside(self.scope.name) if hidden else 0
            self._note.setText(f"{count:,} ticked inside" if count else "")

    def refresh(self) -> None:
        for choice in self.choices.values():
            choice.refresh()
        self._show_note()
        if self.inside:
            self.inside.refresh()

    def rows(self) -> Iterator[FolderRow]:
        yield self
        if self.inside:
            yield from self.inside.rows()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Clicking a folder opens it. One without folders inside is ticked instead."""
        if event.button() is not Qt.MouseButton.LeftButton:
            return
        if event.pos().y() > self.expander.geometry().bottom() + 8:
            return
        if self._nested:
            self.toggle()
            return
        checks = [choice.check for choice in self.choices.values() if choice.check.isEnabled()]
        wanted = not all(check.isChecked() for check in checks)
        for check in checks:
            if check.isChecked() != wanted:
                check.click()


class FolderList(QWidget):
    """Folders next to each other. Long lists are built a part at a time."""

    changed = pyqtSignal()

    def __init__(
        self, scopes: list[Scope], library: Library, selection: Selection, *, full: bool = False
    ) -> None:
        super().__init__()
        self._waiting = scopes
        self._library = library
        self._selection = selection
        self._full = full
        self._rows: list[FolderRow] = []
        self._list = column(spacing=0)
        self._more = button("", self.show_more, "link")
        self.setLayout(column(self._list, row(self._more, None), spacing=0))
        self.show_more()

    def show_more(self) -> None:
        part, self._waiting = self._waiting[:_ROWS_AT_ONCE], self._waiting[_ROWS_AT_ONCE:]
        for scope in part:
            folder = FolderRow(scope, self._library, self._selection, full=self._full)
            folder.changed.connect(self.changed)
            self._rows.append(folder)
            self._list.addWidget(folder)
        self._more.setText(f"Show more ({len(self._waiting):,} left)")
        self._more.setVisible(bool(self._waiting))

    def reveal(self, path: str) -> None:
        """Open the folders around ``path`` so that it is in view."""

        def leads_there(scope: Scope) -> bool:
            return f"{path}/".startswith(f"{scope.name}/")

        if any(leads_there(scope) for scope in self._waiting):
            while not any(leads_there(folder.scope) for folder in self._rows):
                self.show_more()
        for folder in self._rows:
            if leads_there(folder.scope) and folder.scope.name != path:
                folder.expand()
                if folder.inside:
                    folder.inside.reveal(path)

    def refresh(self) -> None:
        for folder in self._rows:
            folder.refresh()

    def rows(self) -> Iterator[FolderRow]:
        for folder in self._rows:
            yield from folder.rows()


class MissingRow(QFrame):
    """A saved choice the server can no longer serve."""

    removed = pyqtSignal(object)

    def __init__(self, source: Source, problem: str) -> None:
        super().__init__()
        self.source = source
        self.setProperty("role", "row")
        text = label(problem, "error", wrap=True)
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
        self._selection = Selection()
        self._library: Library | None = None
        self._folders: FolderList | None = None
        self._found: FolderList | None = None  # takes the tree's place while searching
        self._missing: list[MissingRow] = []
        self._request = 0
        self._max_sources = 16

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
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._apply_filter)
        self._filter.textChanged.connect(lambda: self._filter_timer.start())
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
        for widget in (self._folders, self._found, *self._missing):
            if widget:
                widget.hide()
                widget.deleteLater()
        self._folders = self._found = self._library = None
        self._selection = Selection()
        self._missing = []
        self._validate()

    def _show_folders(self, library: Library) -> None:
        self._library = library
        self._max_sources = library.max_sources
        status = _status(library)
        self._status.setText(status)
        self._status.setVisible(bool(status))
        self._retry.setVisible(bool(status))
        scopes = {scope.name: scope for scope in library.scopes}
        found = []
        for source in self._original.sources if self._original else ():
            scope = scopes.get(source.scope)
            pool = scope.pool(source.media) if scope else None
            if pool and pool.count:
                found.append(source)
            else:
                missing = MissingRow(source, _problem(source, scope))
                missing.removed.connect(self._remove_missing)
                self._missing.append(missing)
                self._list.addWidget(missing)
        self._selection = Selection(found)
        self._folders = FolderList(library.folders_in(), library, self._selection)
        self._folders.changed.connect(self._selection_changed)
        self._list.addWidget(self._folders)
        for source in self._selection.sources():
            self._folders.reveal(source.scope)
        self._filter.setVisible(len(library.scopes) > 8)
        self._apply_filter()
        self._validate()

    def _remove_missing(self, missing: MissingRow) -> None:
        self._missing.remove(missing)
        missing.hide()
        missing.deleteLater()
        self._validate()

    def _selection_changed(self) -> None:
        for folders in (self._folders, self._found):
            if folders:
                folders.refresh()
        self._validate()

    def _apply_filter(self) -> None:
        """Search all folders by name, or by path if a slash is typed."""
        if self._library is None or self._folders is None:
            return
        if self._found:
            self._found.hide()
            self._found.deleteLater()
            self._found = None
        wanted = " ".join(self._filter.text().casefold().replace("/", " / ").split())
        self._folders.setVisible(not wanted)
        if not wanted:
            return

        def matches(scope: Scope) -> bool:
            return wanted in folder_text(scope.name if "/" in wanted else scope.title).casefold()

        scopes = sorted(filter(matches, self._library.scopes), key=lambda s: tree_order(s.name))
        self._found = FolderList(scopes, self._library, self._selection, full=True)
        self._found.changed.connect(self._selection_changed)
        self._list.addWidget(self._found)

    # --- saving --------------------------------------------------------------------------

    def _validate(self) -> None:
        sources = self._selection.sources()
        if self._missing:
            text = "Remove what is missing to save."
        elif not sources:
            text = "Tick the images or videos of at least one folder."
        elif len(sources) > self._max_sources:
            extra = len(sources) - self._max_sources
            text = f"A playlist can hold {self._max_sources} ticks. Remove {extra}."
        else:
            folders = len({source.scope for source in sources})
            text = f"{count_text(folders, 'folder')}, about {' and '.join(self._estimates())}"
        self._summary.setText(text)
        self._save.setEnabled(
            bool(self._name.text().strip())
            and 1 <= len(sources) <= self._max_sources
            and not self._missing
        )

    def _estimates(self) -> list[str]:
        """How much is chosen, for example ["120 images", "3 videos"]."""
        if self._library is None:
            return []
        scopes = {scope.name: scope for scope in self._library.scopes}
        files: dict[Media, int] = {}
        for source in self._selection.sources():
            pool = scopes[source.scope].pool(source.media)
            count = source.estimate(pool.count, self._library.page_size) if pool else 0
            files[source.media] = files.get(source.media, 0) + count
        return [media.count(files[media]) for media in Media if media in files]

    def _store(self) -> None:
        name, sources = self._name.text().strip(), self._selection.sources()
        if self._original is None:
            playlist = Playlist(name, sources)
        else:
            playlist = replace(self._original, name=name, sources=sources)
            if set(sources) != set(self._original.sources):
                # The remembered order was made from other folders.
                playlist = playlist.without_session()
        self._services.store.save_playlist(playlist)
        self.saved.emit()


def _status(library: Library) -> str:
    """What the user should know about the list, above all why there may be no videos in it."""
    if not library.scopes:
        if library.scanning:
            return "The server is still scanning its folders. Try again in a moment."
        return "The server has no folders with images or videos yet."
    if not library.supports_videos:
        return "Only images can be chosen. Videos need imgserve 1.2 or newer on the server."
    if not library.total(Media.VIDEO):
        if library.scanning:
            return "The server is still looking for videos. Try again in a moment."
        return (
            "The server found no videos in these folders. If you added some since its last scan, "
            "use Rescan library in the settings."
        )
    return ""


def _problem(source: Source, scope: Scope | None) -> str:
    if scope is None:
        return f"{folder_text(source.scope)} is no longer on the server."
    if scope.pool(source.media) is None:
        return f"{folder_text(source.scope)}: videos need imgserve 1.2 or newer on the server."
    return f"{folder_text(source.scope)} no longer has any {source.media.value}s."
