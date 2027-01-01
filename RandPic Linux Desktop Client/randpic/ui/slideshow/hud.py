"""The controls that appear over the image, and the panels for details, help and errors."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QKeySequence, QMouseEvent, QPainter, QPaintEvent
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from randpic.ui.slideshow.commands import COMMANDS, GROUPS, MOUSE_HELP
from randpic.ui.widgets import action_button, button, column, label, row

_ACCENT = QColor("#7db3de")
_TRACK = QColor(255, 255, 255, 60)


class PositionBar(QWidget):
    """Where the current image is in the shuffled list. Click or drag to go elsewhere."""

    sought = pyqtSignal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(22)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Position in the playlist")
        self._position = 0
        self._total = 0
        self._drag: int | None = None

    def set_position(self, position: int, total: int) -> None:
        self._position, self._total = position, total
        self.update()

    def _at(self, x: float) -> int:
        fraction = min(max((x - 7) / max(1, self.width() - 14), 0.0), 1.0)
        return round(fraction * max(0, self._total - 1))

    def _show_tip(self, event: QMouseEvent) -> None:
        if self._total:
            text = f"{self._at(event.position().x()) + 1:,}"
            QToolTip.showText(event.globalPosition().toPoint(), text, self)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self._drag = self._at(event.position().x())
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._show_tip(event)
        if self._drag is not None:
            self._drag = self._at(event.position().x())
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag is not None and event.button() is Qt.MouseButton.LeftButton:
            target, self._drag = self._drag, None
            self.sought.emit(target)
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle = self.height() / 2
        track = QRectF(7, middle - 2, self.width() - 14, 4)
        painter.setBrush(_TRACK)
        painter.drawRoundedRect(track, 2, 2)
        position = self._position if self._drag is None else self._drag
        x = track.left() + track.width() * position / max(1, self._total - 1)
        painter.setBrush(_ACCENT)
        painter.drawRoundedRect(QRectF(track.left(), track.top(), x - track.left(), 4), 2, 2)
        painter.drawEllipse(QPointF(x, middle), 7, 7)


class ReadyMeter(QWidget):
    """One mark per upcoming image, filled once it can be shown without waiting."""

    def __init__(self) -> None:
        super().__init__()
        self._marks: list[bool] = []
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_marks(self, marks: list[bool]) -> None:
        if marks == self._marks:
            return
        self._marks = marks
        ready = sum(marks)
        self.setToolTip(f"{ready} of the next {len(marks)} images are ready")
        self.setVisible(bool(marks))
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(max(1, len(self._marks) * 6), 14)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        for index, ready in enumerate(self._marks):
            painter.fillRect(index * 6, 1, 3, 12, _ACCENT if ready else _TRACK)


class TopBar(QWidget):
    def __init__(self, actions: dict[str, QAction], parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("hud")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.name = label("", "heading")
        self.folder = label("", "muted")
        names = ("info", "save", "help", "lock", "fullscreen")
        self.setLayout(
            row(
                action_button(actions["leave"]),
                self.name,
                self.folder,
                None,
                *(action_button(actions[name]) for name in names),
                spacing=6,
                margins=8,
            )
        )
        self.layout().insertSpacing(2, 8)


class BottomBar(QWidget):
    sought = pyqtSignal(int)
    jump = pyqtSignal()

    def __init__(self, actions: dict[str, QAction], parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("hud")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._bar = PositionBar()
        self._bar.sought.connect(self.sought)
        self._counter = action_button(actions["jump"])
        self._counter.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._interval = label("", "muted")
        self._zoom = label("", "muted")
        self._zoom.setMinimumWidth(52)
        self._zoom.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.ready = ReadyMeter()

        left, right = QWidget(), QWidget()
        left.setLayout(row(self._counter, self.ready, None, spacing=10))
        right.setLayout(
            row(
                None,
                self._zoom,
                *(action_button(actions[f"columns_{count}"]) for count in (1, 2, 3)),
                action_button(actions["reshuffle"]),
                spacing=6,
            )
        )
        middle = row(
            action_button(actions["previous"]),
            action_button(actions["autoplay"]),
            action_button(actions["next"]),
            action_button(actions["slower"]),
            self._interval,
            action_button(actions["faster"]),
            spacing=4,
        )
        middle.insertSpacing(3, 14)
        controls = QGridLayout()  # equal side columns keep the play button centred
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addWidget(left, 0, 0)
        controls.addLayout(middle, 0, 1)
        controls.addWidget(right, 0, 2)
        controls.setColumnStretch(0, 1)
        controls.setColumnStretch(2, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(4)
        layout.addWidget(self._bar)
        layout.addLayout(controls)

    def set_position(self, position: int, shown: int, total: int) -> None:
        self._bar.set_position(position, total)
        first, last = position + 1, min(position + shown, total)
        place = f"{first:,}" if first == last else f"{first:,}\u2013{last:,}"
        self._counter.defaultAction().setIconText(f"{place} of {total:,}" if total else "\u2026")

    def set_interval(self, seconds: int) -> None:
        self._interval.setText(f"{seconds} s")

    def set_zoom(self, percent: int | None) -> None:
        self._zoom.setText("" if percent is None else f"{percent}%")


class _Panel(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.hide()


class InfoPanel(_Panel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(16, 14, 18, 14)
        self._grid.setHorizontalSpacing(16)
        self._values: dict[str, QLabel] = {}
        for index, name in enumerate(("Folder", "Size", "Format", "File", "Image", "Zoom")):
            value = label()
            self._grid.addWidget(label(name, "muted"), index, 0)
            self._grid.addWidget(value, index, 1)
            self._values[name] = value

    def set_values(self, **values: str) -> None:
        for name, text in values.items():
            self._values[name].setText(text)
        self.adjustSize()


class HelpPanel(_Panel):
    """The shortcut list, laid out in columns so it fits one screen."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        columns = [QVBoxLayout(), QVBoxLayout(), QVBoxLayout()]
        placement = {"Move": 0, "Auto-play": 0, "View": 1, "Image": 2, "Window": 2}
        for group in GROUPS:
            entries = [
                (", ".join(_key_text(key) for key in command.keys), command.text)
                for command in COMMANDS
                if command.group == group and command.keys
            ]
            columns[placement[group]].addLayout(self._group(group, entries))
        columns[0].addLayout(self._group("Mouse", list(MOUSE_HELP)))
        for layout in columns:
            layout.setSpacing(14)
            layout.addStretch(1)
        self.setLayout(row(*columns, spacing=38, margins=22))

    @staticmethod
    def _group(title: str, entries: list[tuple[str, str]]) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        grid.addWidget(label(title, "heading"), 0, 0, 1, 2)
        for index, (keys, text) in enumerate(entries, start=1):
            grid.addWidget(label(keys), index, 0)
            grid.addWidget(label(text, "muted"), index, 1)
        return grid


class FailurePanel(_Panel):
    """Shown when the slideshow can't continue without the server."""

    retry = pyqtSignal()
    leave = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._text = label("", wrap=True)
        self._again = button("Try again", self.retry.emit, "primary")
        actions = row(self._again, button("Back to playlists", self.leave.emit), None)
        self.setLayout(column(self._text, actions, spacing=16, margins=22))
        self.setFixedWidth(440)

    def show_failure(self, text: str) -> None:
        self._text.setText(text)
        self.setFixedHeight(self.layout().heightForWidth(self.width()))
        self.show()
        self.raise_()
        self._again.setFocus()


def _key_text(key: str) -> str:
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
