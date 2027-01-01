"""Colours and the application style sheet.

Neutral greys keep the interface from tinting how photos look. The one accent is the Prussian
blue of cyanotype prints. The slideshow is always dark, whatever the theme.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

from randpic.desktop.color_scheme import prefers_dark


@dataclass(frozen=True)
class Colors:
    window: str
    surface: str
    hover: str
    field: str
    line: str
    text: str
    muted: str
    accent: str
    on_accent: str
    danger: str


DARK = Colors(
    window="#25282b", surface="#2f3336", hover="#383d41", field="#1c1f21", line="#454b50",
    text="#eceeef", muted="#a9b1b6", accent="#7db3de", on_accent="#0e2231", danger="#f0998a",
)  # fmt: skip
LIGHT = Colors(
    window="#e9ebec", surface="#f8f9f9", hover="#ffffff", field="#ffffff", line="#c3c9cd",
    text="#1c2124", muted="#566067", accent="#1b5583", on_accent="#ffffff", danger="#a8321f",
)  # fmt: skip

_ASSETS = Path(__file__).parent / "assets"
_current = DARK


def colors() -> Colors:
    return _current


def apply(app: QApplication, choice: str) -> None:
    global _current
    dark = prefers_dark() if choice == "system" else choice == "dark"
    _current = DARK if dark else LIGHT
    app.setStyle("Fusion")
    app.setPalette(_palette(_current))
    tint = "dark" if dark else "light"
    arrows = {name: (_ASSETS / f"{name}-{tint}.svg").as_posix() for name in ("up", "down", "tick")}
    app.setStyleSheet(_STYLE.substitute(vars(_current) | arrows))


def _palette(c: Colors) -> QPalette:
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: c.window,
        QPalette.ColorRole.WindowText: c.text,
        QPalette.ColorRole.Base: c.field,
        QPalette.ColorRole.AlternateBase: c.surface,
        QPalette.ColorRole.Text: c.text,
        QPalette.ColorRole.Button: c.surface,
        QPalette.ColorRole.ButtonText: c.text,
        QPalette.ColorRole.ToolTipBase: c.surface,
        QPalette.ColorRole.ToolTipText: c.text,
        QPalette.ColorRole.PlaceholderText: c.muted,
        QPalette.ColorRole.Highlight: c.accent,
        QPalette.ColorRole.HighlightedText: c.on_accent,
        QPalette.ColorRole.Link: c.accent,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    disabled = QPalette.ColorGroup.Disabled
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(disabled, role, QColor(c.muted))
    return palette


_STYLE = Template("""
QWidget { font-size: 14px; }
QToolTip { background: $surface; color: $text; border: 1px solid $line; padding: 5px 7px; }

QLabel[role="title"] { font-size: 26px; font-weight: 500; }
QLabel[role="heading"] { font-size: 17px; font-weight: 500; }
QLabel[role="name"] { font-size: 18px; font-weight: 500; }
QLabel[role="muted"] { color: $muted; }
QLabel[role="error"] { color: $danger; }

QPushButton {
    background: $surface; color: $text; border: 1px solid $line; border-radius: 5px;
    padding: 7px 14px;
}
QPushButton:hover { background: $hover; }
QPushButton:focus { border-color: $accent; }
QPushButton:disabled { color: $muted; background: transparent; }
QPushButton[role="primary"] {
    background: $accent; color: $on_accent; border-color: $accent; font-weight: 500;
}
QPushButton[role="primary"]:focus { border: 2px solid $text; padding: 6px 13px; }
QPushButton[role="primary"]:disabled {
    background: transparent; color: $muted; border-color: $line;
}
QPushButton[role="danger"] { color: $danger; }
QPushButton[role="link"] {
    background: transparent; border: none; color: $accent; padding: 4px 2px; text-align: left;
}
QPushButton[role="link"]:hover, QPushButton[role="link"]:focus { text-decoration: underline; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 5px;
    padding: 6px; }
QToolButton:hover { background: $hover; }
QToolButton:focus { border-color: $accent; }
QToolButton::menu-indicator { image: none; }

QLineEdit, QSpinBox, QComboBox {
    background: $field; border: 1px solid $line; border-radius: 5px; padding: 6px 8px;
    min-height: 20px; selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $accent; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: $muted; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border; width: 22px; border: none; background: transparent;
}
QSpinBox::up-button { subcontrol-position: top right; margin: 2px 2px 0 0; }
QSpinBox::down-button { subcontrol-position: bottom right; margin: 0 2px 2px 0; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: $surface; }
QSpinBox::up-arrow { image: url($up); width: 12px; height: 12px; }
QSpinBox::down-arrow, QComboBox::down-arrow { image: url($down); width: 12px; height: 12px; }
QSpinBox::up-arrow:off, QSpinBox::down-arrow:off { image: none; }
QComboBox::drop-down { border: none; width: 26px; }
QCheckBox { outline: none; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid $muted; border-radius: 3px; background: $field;
}
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url($tick); }
QCheckBox::indicator:disabled { border-color: $line; background: transparent; }
QCheckBox::indicator:checked:disabled { border-color: $muted; background: $muted; }
QCheckBox:focus { color: $accent; }
QCheckBox::indicator:focus { border-color: $accent; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $line; outline: none; }

QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QListWidget#sections { background: transparent; border: none; outline: none; }
QListWidget#sections::item { padding: 9px 12px; border-radius: 5px; }
QListWidget#sections::item:hover { background: $surface; }
QListWidget#sections::item:selected { background: $surface; color: $accent; }

QFrame[role="row"] { border: none; border-bottom: 1px solid $line; }
QFrame[role="row"]:hover { background: $surface; }
QFrame[role="row"]:focus { background: $surface; border-bottom: 1px solid $accent; }
QFrame[role="line"] { background: $line; max-height: 1px; border: none; }

QProgressBar { background: $line; border: none; border-radius: 1px; max-height: 3px; }
QProgressBar::chunk { background: $accent; border-radius: 1px; }

QMenu { background: $surface; border: 1px solid $line; padding: 5px; }
QMenu::item { padding: 6px 26px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: $accent; color: $on_accent; }
QMenu::item:disabled { color: $muted; }
QMenu::separator { height: 1px; background: $line; margin: 5px 6px; }

#hud, #panel { background: rgba(20, 22, 24, 215); }
#panel { background: rgba(20, 22, 24, 236); border-radius: 8px; }
#hud *, #panel * { color: #eceeef; }
#hud QLabel, #panel QLabel { background: transparent; }
#hud QLabel[role="muted"], #panel QLabel[role="muted"] { color: #b4bbc0; }
#hud QToolButton:hover { background: rgba(255, 255, 255, 34); }
#hud QToolButton:checked { background: rgba(125, 179, 222, 70); }
#hud QToolButton:disabled { color: #7c8388; }
#panel QPushButton { background: rgba(255, 255, 255, 26); border-color: rgba(255, 255, 255, 60); }
#panel QPushButton:hover { background: rgba(255, 255, 255, 46); }
#panel QPushButton[role="primary"] { background: #7db3de; color: #0e2231; border-color: #7db3de; }
#pill { background: rgba(20, 22, 24, 225); color: #eceeef; border-radius: 14px;
    padding: 8px 18px; }
""")
