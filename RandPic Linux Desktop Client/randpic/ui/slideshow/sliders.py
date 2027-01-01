"""The bars on the controls that can be clicked, dragged and rolled over."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QWheelEvent
from PyQt6.QtWidgets import QToolTip, QWidget

ACCENT = QColor("#7db3de")
TRACK = QColor(255, 255, 255, 60)
_LOADED = QColor(255, 255, 255, 90)
_MARGIN = 7


class SliderBar(QWidget):
    """A fraction from 0 to 1. ``dragged`` follows the pointer, ``chosen`` comes at the end."""

    dragged = pyqtSignal(float)
    chosen = pyqtSignal(float)
    rolled = pyqtSignal(int)  # wheel steps
    color = ACCENT

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setFixedHeight(22)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)
        self._value = 0.0
        self._loaded = 0.0
        self._drag: float | None = None

    def set_value(self, value: float, loaded: float = 0.0) -> None:
        if (value, loaded) != (self._value, self._loaded):
            self._value, self._loaded = value, loaded
            self.update()

    def tip(self, fraction: float) -> str:
        """What the pointer is over, in words."""
        return ""

    def _at(self, event: QMouseEvent) -> float:
        width = max(1, self.width() - 2 * _MARGIN)
        return min(max((event.position().x() - _MARGIN) / width, 0.0), 1.0)

    def _drag_to(self, event: QMouseEvent) -> None:
        self._drag = self._at(event)
        self.dragged.emit(self._drag)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self._drag_to(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if text := self.tip(self._at(event)):
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        if self._drag is not None:
            self._drag_to(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag is not None and event.button() is Qt.MouseButton.LeftButton:
            self._value, self._drag = self._drag, None
            self.chosen.emit(self._value)
            self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() // 120
        if steps:
            self.rolled.emit(steps)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle, width = self.height() / 2, self.width() - 2 * _MARGIN
        value = self._value if self._drag is None else self._drag
        for color, part in ((TRACK, 1.0), (_LOADED, self._loaded), (self.color, value)):
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(_MARGIN, middle - 2, width * min(part, 1.0), 4), 2, 2)
        painter.drawEllipse(QPointF(_MARGIN + width * value, middle), 7, 7)


class PositionBar(SliderBar):
    """Where the current item is in the shuffled list."""

    sought = pyqtSignal(int)
    color = QColor("#a9b1b6")  # not to be mistaken for the bar of a video

    def __init__(self) -> None:
        super().__init__("Position in the playlist")
        self._total = 0
        self.chosen.connect(lambda fraction: self.sought.emit(self._index(fraction)))

    def set_position(self, position: int, total: int) -> None:
        self._total = total
        self.set_value(position / max(1, total - 1))

    def _index(self, fraction: float) -> int:
        return round(fraction * max(0, self._total - 1))

    def tip(self, fraction: float) -> str:
        return f"{self._index(fraction) + 1:,}" if self._total else ""


class TimeBar(SliderBar):
    """Where playback is in the video, and how much has arrived."""

    def __init__(self) -> None:
        super().__init__("Position in the video")
        self._duration = 0.0

    def set_time(self, position: float, buffered: float, duration: float) -> None:
        self._duration = duration
        length = max(duration, 0.001)
        self.set_value(min(position / length, 1.0), max(0.0, buffered / length))

    def tip(self, fraction: float) -> str:
        return time_text(fraction * self._duration) if self._duration else ""


def time_text(seconds: float) -> str:
    """For example "0:07" or "1:02:03"."""
    whole = max(0, int(seconds))
    minutes, rest = divmod(whole, 60)
    if minutes < 60:
        return f"{minutes}:{rest:02}"
    return f"{minutes // 60}:{minutes % 60:02}:{rest:02}"
