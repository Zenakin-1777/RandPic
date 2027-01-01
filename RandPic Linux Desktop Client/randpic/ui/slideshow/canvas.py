"""Draws one to three images and turns mouse input into intentions."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
    QEasingCurve,
    QElapsedTimer,
    QIODevice,
    QPointF,
    QRect,
    QRectF,
    QSizeF,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QMovie,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PyQt6.QtWidgets import QWidget

from randpic.imaging.decoder import DecodedImage

ZOOM_STEP = 1.25
MAX_ZOOM = 16.0
_CLICK_SLOP = 6
_BACK_ZONE = 0.3  # the left part of the window that goes back, as in the phone app
_FADE_MS = 260
_GAP = 6


@dataclass
class Cell:
    """The space for one image, and how that image is being looked at."""

    picture: DecodedImage | None = None
    levels: list[QImage] = field(default_factory=list)  # full size and smaller, once needed
    movie: QMovie | None = None
    message: str = ""
    loading: bool = False
    zoom: float | None = None  # screen points per image pixel; None follows the scale mode
    pan: QPointF = field(default_factory=QPointF)
    rotation: int = 0

    @property
    def source(self) -> QSizeF:
        """Size of the original in pixels, as rotated by the user."""
        if self.picture is None:
            return QSizeF()
        size = QSizeF(self.picture.width, self.picture.height)
        return size.transposed() if self.rotation % 180 else size

    def stop(self) -> None:
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None


class Canvas(QWidget):
    forward = pyqtSignal()
    backward = pyqtSignal()
    menu_requested = pyqtSignal(object)  # global position
    pointer_moved = pyqtSignal(object)  # position in the canvas
    viewport_changed = pyqtSignal()
    view_changed = pyqtSignal()  # zoom, pan or active image changed
    detail_needed = pyqtSignal(int)  # cell index whose full-size pixels are now visible

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.cells = [Cell()]
        self.scale_mode = "fit"
        self.enlarge_small = True
        self.blur_backdrop = False
        self.wheel_zooms = False
        self.left_goes_back = True
        self._active = 0
        self._press: QPointF | None = None
        self._last_drag = QPointF()
        self._dragging = False
        self._wheel = 0
        self._wheel_pause = QElapsedTimer()
        self._old_frame: QPixmap | None = None
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(_FADE_MS)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._fade.valueChanged.connect(lambda _: self.update())
        self._fade.finished.connect(self._end_fade)
        self._spin = QTimer(self)
        self._spin.setInterval(33)
        self._spin.timeout.connect(self.update)
        self._spin_clock = QElapsedTimer()
        self._spin_clock.start()

    # --- content -------------------------------------------------------------------------

    def set_columns(self, columns: int) -> None:
        for cell in self.cells:
            cell.stop()
        self.cells = [Cell() for _ in range(columns)]
        self._active = 0
        self.update()

    def show_picture(self, index: int, picture: DecodedImage) -> None:
        cell = self.cells[index]
        if cell.picture is picture:
            return
        cell.stop()
        self.cells[index] = cell = Cell(picture=picture)
        if picture.animation is not None:
            self._start_movie(cell, picture.animation)
        self._after_view_change(index)

    def replace_picture(self, index: int, picture: DecodedImage) -> None:
        """The same image decoded at another size: keep zoom, rotation and animation."""
        self.cells[index].picture = picture
        self._after_view_change(index)

    def show_message(self, index: int, message: str) -> None:
        self.cells[index].stop()
        self.cells[index] = Cell(message=message)
        self._after_view_change(index)

    def show_loading(self, index: int) -> None:
        self.cells[index].stop()
        self.cells[index] = Cell(loading=True)
        self._after_view_change(index)

    def show_nothing(self, index: int) -> None:
        self.show_message(index, "")

    def set_levels(self, index: int, levels: list[QImage]) -> None:
        self.cells[index].levels = levels
        self.update()

    def begin_fade(self) -> None:
        """Blend from what is on screen now to whatever is shown next."""
        self._fade.stop()
        self._old_frame = self.grab()
        self._fade.start()

    def _end_fade(self) -> None:
        self._old_frame = None
        self.update()

    def _start_movie(self, cell: Cell, data: bytes) -> None:
        movie = QMovie(self)
        buffer = QBuffer(movie)
        buffer.setData(QByteArray(data))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        movie.setDevice(buffer)
        movie.frameChanged.connect(lambda _: self.update())
        cell.movie = movie
        movie.start()

    # --- geometry ------------------------------------------------------------------------

    @property
    def active(self) -> int:
        """The image that zooming, rotating and saving apply to: the one under the pointer."""
        return min(self._active, len(self.cells) - 1)

    def cell_rect(self, index: int) -> QRectF:
        columns = len(self.cells)
        width = (self.width() - _GAP * (columns - 1)) / columns
        return QRectF(index * (width + _GAP), 0, width, self.height())

    def decode_size(self) -> tuple[int, int]:
        """Size of one cell in physical pixels."""
        rect, ratio = self.cell_rect(0), self.devicePixelRatioF()
        return max(1, round(rect.width() * ratio)), max(1, round(rect.height() * ratio))

    def scale_of(self, index: int) -> float:
        cell, rect = self.cells[index], self.cell_rect(index)
        if cell.zoom is not None:
            return cell.zoom
        source = cell.source
        if source.isEmpty() or rect.isEmpty():
            return 1.0
        actual = 1.0 / self.devicePixelRatioF()
        ratios = rect.width() / source.width(), rect.height() / source.height()
        if self.scale_mode == "actual":
            return actual
        if self.scale_mode == "fill":
            return max(ratios)
        fitted = min(ratios)
        return fitted if self.enlarge_small else min(fitted, actual)

    def zoom_percent(self) -> int:
        return round(self.scale_of(self.active) * self.devicePixelRatioF() * 100)

    @property
    def zoomed(self) -> bool:
        return any(cell.zoom is not None for cell in self.cells)

    def _picture_rect(self, index: int) -> QRectF:
        size = self.cells[index].source * self.scale_of(index)
        center = self.cell_rect(index).center() + self.cells[index].pan
        return QRectF(center - QPointF(size.width() / 2, size.height() / 2), size)

    def _overflows(self, index: int) -> bool:
        size, rect = self._picture_rect(index), self.cell_rect(index)
        return size.width() > rect.width() + 1 or size.height() > rect.height() + 1

    def _clamp_pan(self, index: int) -> None:
        cell, rect = self.cells[index], self.cell_rect(index)
        size = cell.source * self.scale_of(index)
        spare_x = max(0.0, (size.width() - rect.width()) / 2)
        spare_y = max(0.0, (size.height() - rect.height()) / 2)
        cell.pan = QPointF(
            min(max(cell.pan.x(), -spare_x), spare_x), min(max(cell.pan.y(), -spare_y), spare_y)
        )

    # --- view commands -------------------------------------------------------------------

    def set_scale_mode(self, mode: str) -> None:
        self.scale_mode = mode
        self.reset_view()

    def reset_view(self) -> None:
        for index, cell in enumerate(self.cells):
            cell.zoom, cell.pan = None, QPointF()
            self._after_view_change(index)

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        index = self.active
        if self.cells[index].picture is None:
            return
        self._zoom_to(self.scale_of(index) * factor, anchor)

    def toggle_actual_size(self, anchor: QPointF) -> None:
        index = self.active
        cell = self.cells[index]
        if cell.picture is None:
            return
        actual = 1.0 / self.devicePixelRatioF()
        if cell.zoom is not None:
            cell.zoom, cell.pan = None, QPointF()
            self._after_view_change(index)
        elif math.isclose(self.scale_of(index), actual, rel_tol=0.01):
            self._zoom_to(actual * 2, anchor)
        else:
            self._zoom_to(actual, anchor)

    def rotate(self, degrees: int) -> None:
        cell = self.cells[self.active]
        cell.rotation = (cell.rotation + degrees) % 360
        cell.zoom, cell.pan = None, QPointF()
        self._after_view_change(self.active)

    def _zoom_to(self, scale: float, anchor: QPointF | None) -> None:
        index = self.active
        cell, rect = self.cells[index], self.cell_rect(index)
        before = self.scale_of(index)
        source = cell.source
        actual = 1.0 / self.devicePixelRatioF()
        fitted = min(rect.width() / source.width(), rect.height() / source.height())
        scale = min(max(scale, min(fitted, actual) * 0.5), max(MAX_ZOOM * actual, fitted))
        # Keep the point under the pointer where it is.
        point = (anchor or rect.center()) - rect.center()
        cell.pan = point - (point - cell.pan) * (scale / before)
        cell.zoom = scale
        self._after_view_change(index)

    def _after_view_change(self, index: int) -> None:
        self._clamp_pan(index)
        cell = self.cells[index]
        if cell.picture and not cell.movie and not cell.levels:
            shown = self.scale_of(index) * self.devicePixelRatioF()
            have = cell.picture.image.width() / cell.picture.width
            if have < 0.999 and shown > have * 1.02:
                self.detail_needed.emit(index)
        spinning = any(cell.loading for cell in self.cells)
        if spinning != self._spin.isActive():
            self._spin.start() if spinning else self._spin.stop()
        self._update_cursor()
        self.view_changed.emit()
        self.update()

    # --- painting ------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(event.rect(), Qt.GlobalColor.black)
        for index in range(len(self.cells)):
            self._paint_cell(painter, index)
        if self._old_frame is not None:
            painter.setOpacity(float(self._fade.currentValue() or 0.0))
            painter.drawPixmap(self.rect(), self._old_frame)

    def _paint_cell(self, painter: QPainter, index: int) -> None:
        cell, rect = self.cells[index], self.cell_rect(index)
        painter.save()
        painter.setClipRect(rect)
        if cell.loading:
            self._paint_spinner(painter, rect)
        elif cell.message:
            painter.setPen(QColor("#b4bbc0"))
            inner = rect.adjusted(30, 0, -30, 0)
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(inner, int(flags), cell.message)
        elif cell.picture is not None:
            if self.blur_backdrop and cell.picture.ambient is not None:
                self._paint_backdrop(painter, rect, cell.picture.ambient)
            self._paint_picture(painter, index)
        painter.restore()

    @staticmethod
    def _paint_backdrop(painter: QPainter, rect: QRectF, ambient: QImage) -> None:
        """Cover ``rect``, cropping whichever sides don't fit."""
        size = QSizeF(ambient.size())
        ratio = min(size.width() / rect.width(), size.height() / rect.height())
        part = QRectF(QPointF(), rect.size() * ratio)
        part.moveCenter(QPointF(size.width() / 2, size.height() / 2))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(rect, ambient, part)

    def _paint_picture(self, painter: QPainter, index: int) -> None:
        cell = self.cells[index]
        target = self._picture_rect(index)
        ratio = self.devicePixelRatioF()
        image = self._best_image(cell, self.scale_of(index) * ratio)
        # Zoomed in beyond 300%, show the pixels themselves instead of smearing them.
        magnified = self.scale_of(index) * ratio >= 3 and cell.zoom is not None
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not magnified)
        if cell.rotation:
            painter.translate(target.center())
            painter.rotate(cell.rotation)
            size = target.size().transposed() if cell.rotation % 180 else target.size()
            target = QRectF(QPointF(-size.width() / 2, -size.height() / 2), size)
        elif cell.zoom is None:
            target = QRectF(QRect(target.toAlignedRect()) if ratio == 1.0 else target)
        painter.drawImage(target, image)

    @staticmethod
    def _best_image(cell: Cell, scale: float) -> QImage:
        """The smallest version that still has enough pixels for ``scale``."""
        assert cell.picture is not None
        if cell.movie:
            frame = cell.movie.currentImage()
            return cell.picture.image if frame.isNull() else frame
        needed = cell.picture.width * scale * 0.98
        candidates = sorted([cell.picture.image, *cell.levels], key=lambda image: image.width())
        return next((i for i in candidates if i.width() >= needed), candidates[-1])

    def _paint_spinner(self, painter: QPainter, rect: QRectF) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#8c959b"), 3, cap=Qt.PenCapStyle.RoundCap))
        circle = QRectF(0, 0, 34, 34)
        circle.moveCenter(rect.center())
        painter.drawArc(circle, -int(self._spin_clock.elapsed() * 0.36) * 16, 100 * 16)

    # --- input ---------------------------------------------------------------------------

    def _activate(self, position: QPointF) -> None:
        for index in range(len(self.cells)):
            if self.cell_rect(index).contains(position) and index != self._active:
                self._active = index
                self.view_changed.emit()

    def _update_cursor(self) -> None:
        if self.cursor().shape() is Qt.CursorShape.BlankCursor:
            return
        if self._dragging:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._overflows(self.active):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def hide_cursor(self) -> None:
        self.setCursor(Qt.CursorShape.BlankCursor)

    def restore_cursor(self) -> None:
        if self.cursor().shape() is Qt.CursorShape.BlankCursor:
            self.unsetCursor()
        self._update_cursor()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._activate(event.position())
        match event.button():
            case Qt.MouseButton.LeftButton:
                self._press = self._last_drag = event.position()
            case Qt.MouseButton.MiddleButton:
                self.toggle_actual_size(event.position())
            case Qt.MouseButton.BackButton:
                self.backward.emit()
            case Qt.MouseButton.ForwardButton:
                self.forward.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.mousePressEvent(event)  # fast clicking arrives as double-clicks; each one counts

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = event.position()
        if self._press is not None:
            moved = (position - self._press).manhattanLength()
            if not self._dragging and moved > _CLICK_SLOP and self._overflows(self.active):
                self._dragging = True
            if self._dragging:
                self.cells[self.active].pan += position - self._last_drag
                self._after_view_change(self.active)
            self._last_drag = position
        else:
            self._activate(position)
        self.pointer_moved.emit(position)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton or self._press is None:
            return
        press, dragged = self._press, self._dragging
        self._press, self._dragging = None, False
        self._update_cursor()
        if dragged or (event.position() - press).manhattanLength() > _CLICK_SLOP:
            return
        if self.left_goes_back and press.x() < self.width() * _BACK_ZONE:
            self.backward.emit()
        else:
            self.forward.emit()

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(event.globalPos())

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y() or -event.angleDelta().x()
        zooming = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if zooming or self.wheel_zooms or self.cells[self.active].zoom is not None:
            self.zoom_by(ZOOM_STEP ** (delta / 120), event.position())
            return
        # Smooth-scrolling mice and touchpads send many small steps; add them up to whole ones.
        if self._wheel_pause.isValid() and self._wheel_pause.elapsed() > 300:
            self._wheel = 0
        self._wheel_pause.start()
        self._wheel += delta
        while abs(self._wheel) >= 120:
            step = 120 if self._wheel > 0 else -120
            self._wheel -= step
            self.backward.emit() if step > 0 else self.forward.emit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._fade.stop()
        self._end_fade()
        for index in range(len(self.cells)):
            self._clamp_pan(index)
        self.viewport_changed.emit()
