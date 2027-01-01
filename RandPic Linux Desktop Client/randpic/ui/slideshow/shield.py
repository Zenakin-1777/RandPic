"""Covers the slideshow so that no click or key gets through, for cats, children and cleaning."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QKeySequence
from PyQt6.QtWidgets import QWidget


class InputShield(QWidget):
    """Takes all input while visible. Only its own shortcut takes it down."""

    lifted = pyqtSignal()
    touched = pyqtSignal()  # something else was pressed

    def __init__(self, key: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._key = QKeySequence(key)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.hide()

    def raise_shield(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus()

    def event(self, event: QEvent) -> bool:
        match event.type():
            case QEvent.Type.ShortcutOverride:
                event.accept()  # keeps every shortcut in the window from running
                return True
            case QEvent.Type.KeyPress:
                assert isinstance(event, QKeyEvent)
                if QKeySequence(event.keyCombination()) == self._key:
                    self.lifted.emit()
                elif not event.isAutoRepeat():
                    self.touched.emit()
                return True
            case QEvent.Type.MouseButtonPress:
                self.touched.emit()
                return True
            case (
                QEvent.Type.KeyRelease
                | QEvent.Type.MouseButtonRelease
                | QEvent.Type.MouseButtonDblClick
                | QEvent.Type.MouseMove
                | QEvent.Type.Wheel
                | QEvent.Type.ContextMenu
            ):
                return True
        return super().event(event)
