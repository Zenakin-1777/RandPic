"""Line icons drawn on a 24-unit grid, tinted for the surface they sit on."""

from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

ON_IMAGE = "#eceeef"

_SHAPES = {
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "next": '<path d="M9 5l7 7-7 7"/>',
    "expand": '<path d="M9.5 7l5 5-5 5"/>',
    "collapse": '<path d="M7 9.5l5 5 5-5"/>',
    "previous": '<path d="M15 5l-7 7 7 7"/>',
    "play": '<path d="M8 5l11 7-11 7z" fill="COLOR"/>',
    "pause": '<path d="M8 5v14M16 5v14" stroke-width="3"/>',
    "autoplay": '<path d="M20 12a8 8 0 11-2.6-5.9M20 3.5V7.5h-4"/>'
    '<path d="M10 8.8l5 3.2-5 3.2z" fill="COLOR"/>',
    "skip_back": '<path d="M11 6l-6 6 6 6M18 6l-6 6 6 6"/>',
    "skip_forward": '<path d="M13 6l6 6-6 6M6 6l6 6-6 6"/>',
    "sound_on": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="COLOR"/>'
    '<path d="M15.5 9.2a4 4 0 010 5.6M18 6.7a7.5 7.5 0 010 10.6"/>',
    "sound_off": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="COLOR"/>'
    '<path d="M15.5 9.5l5 5M20.5 9.5l-5 5"/>',
    "repeat": '<path d="M17 3.5L20 6.5l-3 3M20 6.5H8a4 4 0 00-4 4v1M7 20.5l-3-3 3-3M4 17.5h12a4 4 '
    '0 004-4v-1"/>',
    "shield": '<path d="M12 3.5l7 2.5v5.5c0 4.3-2.9 7.4-7 9-4.1-1.6-7-4.7-7-9V6z"/>'
    '<path d="M9 9.5l6 6M15 9.5l-6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "more": '<circle cx="12" cy="5" r="1.2" fill="COLOR"/><circle cx="12" cy="12" r="1.2"'
    ' fill="COLOR"/><circle cx="12" cy="19" r="1.2" fill="COLOR"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/>'
    '<circle cx="9" cy="17" r="2"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="1.5"/><path d="M8 11V8a4 4 0 018 0v3"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.5v.5"/>',
    "save": '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>',
    "keyboard": '<rect x="3" y="6" width="18" height="12" rx="1.5"/>'
    '<path d="M7 10h.5M11 10h.5M15 10h.5M8 14h8"/>',
    "enter_fullscreen": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "leave_fullscreen": '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
    "shuffle": '<path d="M4 7h3.5L16 17h4M4 17h3.5l2.2-2.6M13.6 9.8L16 7h4M17.5 4.5L20 7l-2.5 2.5'
    'M17.5 14.5L20 17l-2.5 2.5"/>',
    "one": '<rect x="4" y="5" width="16" height="14" rx="1"/>',
    "two": '<rect x="3" y="5" width="8" height="14" rx="1"/>'
    '<rect x="13" y="5" width="8" height="14" rx="1"/>',
    "three": '<rect x="2" y="5" width="5.4" height="14" rx="1"/>'
    '<rect x="9.3" y="5" width="5.4" height="14" rx="1"/>'
    '<rect x="16.6" y="5" width="5.4" height="14" rx="1"/>',
}


@lru_cache(maxsize=256)
def icon(name: str, color: str) -> QIcon:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="COLOR" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
        f"{_SHAPES[name]}</svg>"
    ).replace("COLOR", color)
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for size in (20, 40, 60):  # crisp at 100%, 200% and 300% display scaling
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        result.addPixmap(pixmap)
    return result
