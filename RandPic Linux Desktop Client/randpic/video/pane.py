"""Draws what a ``Player`` plays, as an ordinary widget other widgets can lie on top of."""

from __future__ import annotations

import ctypes
import logging
import math
from functools import lru_cache
from typing import Any

from PyQt6.QtCore import QByteArray, QPointF, QRect, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QOffscreenSurface, QOpenGLContext
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QWidget

from randpic.video.player import Player, VideoError, load_library

log = logging.getLogger(__name__)

_GL_RENDERER = 0x1F01
# Without a graphics card, for example in a virtual machine, OpenGL runs on the processor. That is
# too slow for good scaling, and Mesa's version sometimes draws libmpv's 16-bit textures black.
_SOFTWARE_RENDERERS = (b"llvmpipe", b"softpipe", b"SwiftShader")
_SIMPLE_DRAWING = {
    "fbo-format": "rgba8", "scale": "bilinear", "cscale": "bilinear", "dscale": "bilinear",
}  # fmt: skip


class NoOpenGL(VideoError):
    def __init__(self) -> None:
        super().__init__("Videos need OpenGL, which isn't working on this computer.")


@lru_cache(maxsize=1)
def opengl_works() -> bool:
    """Whether OpenGL widgets can be used. Without OpenGL they would crash the app."""
    context, surface = QOpenGLContext(), QOffscreenSurface()
    surface.create()
    works = context.create() and context.makeCurrent(surface)
    context.doneCurrent()
    return works


class VideoPane(QOpenGLWidget):
    """Raises ``VideoError`` if videos can't be played on this computer."""

    _frame_waiting = pyqtSignal()  # from libmpv's thread

    def __init__(self, parent: QWidget, *, hardware_decoding: bool) -> None:
        if not opengl_works():
            raise NoOpenGL
        super().__init__(parent)
        self.hide()
        # Mouse input belongs to the canvas below, which treats images and videos alike.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._context: Any = None
        self._view: dict[str, float] = {}
        self._frame_waiting.connect(self._take_frame)
        self.player = Player(hardware_decoding=hardware_decoding, parent=self)
        self.grabFramebuffer()  # creates the OpenGL context, which libmpv needs to begin
        if self._context is None:
            self.player.close()
            raise NoOpenGL

    def initializeGL(self) -> None:
        library = load_library()

        def address_of(_: object, name: bytes) -> int:
            context = QOpenGLContext.currentContext()
            return int(context.getProcAddress(QByteArray(name)) or 0) if context else 0

        self._free_context()
        get_string = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_uint)(
            address_of(None, b"glGetString")
        )
        renderer = get_string(_GL_RENDERER) or b""
        log.debug("OpenGL renderer: %s", renderer.decode(errors="replace"))
        if renderer.startswith(_SOFTWARE_RENDERERS):
            for name, value in _SIMPLE_DRAWING.items():
                self.player.set(name, value)
        self._address_of = library.MpvGlGetProcAddressFn(address_of)
        self._context = library.MpvRenderContext(
            self.player.mpv, "opengl", opengl_init_params={"get_proc_address": self._address_of}
        )
        self._context.update_cb = self._frame_waiting.emit

    def _take_frame(self) -> None:
        if self.isVisible():
            self.update()
        elif self._context is not None:
            # Qt doesn't draw hidden widgets, but libmpv waits 0.2 seconds for each frame nobody
            # takes, and only reports a video as ready after the second.
            self.makeCurrent()
            self.paintGL()
            self.doneCurrent()

    def paintGL(self) -> None:
        if self._context is None:
            return
        ratio = self.devicePixelRatioF()
        self._context.render(
            flip_y=True,
            block_for_target_time=False,  # this is the interface thread
            opengl_fbo={
                "w": round(self.width() * ratio),
                "h": round(self.height() * ratio),
                "fbo": self.defaultFramebufferObject(),
            },
        )

    def arrange(self, area: QRect, size: QSizeF, scale: float, pan: QPointF, turn: int) -> None:
        """Fill ``area`` with the video at ``scale``, moved by ``pan`` and turned clockwise.

        ``size`` is the video's, after turning.
        """
        if self.geometry() != area:
            self.setGeometry(area)
        if size.isEmpty() or area.isEmpty() or scale <= 0:
            return
        # libmpv wants all of it relative to the largest size at which everything is visible.
        fitted = min(area.width() / size.width(), area.height() / size.height())
        view = {
            "video-zoom": round(math.log2(scale / fitted), 5),
            "video-pan-x": round(pan.x() / (size.width() * scale), 5),
            "video-pan-y": round(pan.y() / (size.height() * scale), 5),
            "video-rotate": turn % 360,
        }
        for name, value in view.items():
            if self._view.get(name) != value:
                self.player.set(name, value)
        self._view = view

    def close_player(self) -> None:
        """Release libmpv. The widget is of no use afterwards."""
        self._free_context()
        self.player.close()

    def _free_context(self) -> None:
        if self._context is not None:
            context, self._context = self._context, None
            self.makeCurrent()
            context.update_cb = None
            context.free()
            self.doneCurrent()
