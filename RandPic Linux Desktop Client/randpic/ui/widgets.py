"""Small building blocks shared by the screens."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QWheelEvent
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from randpic.ui import theme
from randpic.ui.icons import icon

CONTENT_WIDTH = 820


def label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(wrap)
    if role:
        result.setProperty("role", role)
    return result


def count_text(count: int, noun: str) -> str:
    return f"{count:,} {noun}" if count == 1 else f"{count:,} {noun}s"


def set_role(widget: QWidget, role: str) -> None:
    """Change how a widget is styled after it was created."""
    widget.setProperty("role", role)
    style = widget.style()
    if style:
        style.unpolish(widget)
        style.polish(widget)


def button(text: str, on_click: Callable[[], object], role: str = "") -> QPushButton:
    result = QPushButton(text)
    result.setAutoDefault(True)  # Enter presses the focused button
    if role:
        result.setProperty("role", role)
    if role == "link":
        result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.clicked.connect(lambda: on_click())
    return result


def icon_button(
    name: str, tip: str, on_click: Callable[[], object] | None = None, color: str = ""
) -> QToolButton:
    result = QToolButton()
    result.setIcon(icon(name, color or theme.colors().text))
    result.setIconSize(QSize(20, 20))
    result.setToolTip(tip)
    result.setAccessibleName(tip)
    if on_click:
        result.clicked.connect(lambda: on_click())
    return result


def action_button(action: QAction) -> QToolButton:
    """A button on the slideshow controls. It never takes keyboard focus from the slideshow."""
    result = QToolButton()
    result.setDefaultAction(action)
    result.setIconSize(QSize(20, 20))
    result.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return result


def line() -> QFrame:
    result = QFrame()
    result.setProperty("role", "line")
    result.setFixedHeight(1)
    return result


def column(*children: QWidget | QLayout, spacing: int = 8, margins: int = 0) -> QVBoxLayout:
    return _fill(QVBoxLayout(), children, spacing, margins)


def row(*children: QWidget | QLayout | None, spacing: int = 8, margins: int = 0) -> QHBoxLayout:
    """Lay widgets out side by side. ``None`` marks where spare width goes."""
    return _fill(QHBoxLayout(), children, spacing, margins)


def _fill(layout, children, spacing, margins):
    layout.setSpacing(spacing)
    layout.setContentsMargins(margins, margins, margins, margins)
    for child in children:
        if child is None:
            layout.addStretch(1)
        elif isinstance(child, QWidget):
            layout.addWidget(child)
        else:
            layout.addLayout(child)
    return layout


def centered(content: QWidget, width: int = CONTENT_WIDTH) -> QHBoxLayout:
    """Keep ``content`` readable on wide monitors by limiting its width."""
    content.setMaximumWidth(width)
    layout = QHBoxLayout()
    layout.setContentsMargins(28, 0, 28, 0)
    layout.addStretch(1)
    layout.addWidget(content, 100)
    layout.addStretch(1)
    return layout


class NumberBox(QSpinBox):
    """A spin box that lets the wheel scroll the page unless it has focus."""

    def __init__(self, low: int, high: int, value: int, suffix: str = "") -> None:
        super().__init__()
        self.setRange(low, high)
        self.setValue(value)
        self.setSuffix(suffix)
        self.setGroupSeparatorShown(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumWidth(110)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class ChoiceBox(QComboBox):
    """A combo box over ``(value, text)`` pairs."""

    def __init__(self, choices: list[tuple[str, str]], value: str) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for key, text in choices:
            self.addItem(text, key)
        self.setCurrentIndex(max(0, self.findData(value)))

    def value(self) -> str:
        return str(self.currentData())

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


def confirm(parent: QWidget, title: str, text: str, action: str) -> bool:
    """Ask before something that can't be undone. Escape and Enter both keep things as they are."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(title)
    box.setInformativeText(text)
    yes = box.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
    keep = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(keep)
    box.exec()
    return box.clickedButton() is yes
