"""Turning image files into ``QImage``s. Runs on worker threads.

Qt decodes the common formats. HEIC, AVIF and whatever else GTK apps on this computer can open
go through GdkPixbuf, so installing a loader for one makes it work here too.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PyQt6.QtGui import QColor, QColorSpace, QImage, QImageIOHandler, QImageReader, QPainter

log = logging.getLogger(__name__)

# Qt refuses images above 256 MB decoded by default, which large panoramas exceed.
QImageReader.setAllocationLimit(1024)

_UNLIMITED = 1 << 20
_TYPICAL_PIXELS = 24_000_000

_AMBIENT_SIZE = 20  # longest side, in pixels, that the blurred backdrop starts from


class UndecodableImage(Exception):
    def __init__(self) -> None:
        super().__init__("The file is damaged, or in a format this computer can't display.")


@dataclass(frozen=True)
class DecodeSpec:
    """How large an image needs to be: the space it goes in, in physical pixels."""

    width: int
    height: int
    cover: bool = False  # fill the space and overflow, rather than fit inside it
    ambient: bool = False  # also make a blurred copy for the backdrop

    @classmethod
    def original(cls, ambient: bool = False) -> DecodeSpec:
        """Every pixel, however large the image is."""
        return cls(_UNLIMITED, _UNLIMITED, cover=True, ambient=ambient)

    @property
    def expected_memory(self) -> int:
        """Roughly how much one decoded image takes; for planning ahead."""
        return min(self.width * self.height, _TYPICAL_PIXELS) * 4

    def target(self, source: QSize) -> QSize:
        """The size to decode ``source`` at. Never larger than the original."""
        ratios = (self.width / source.width(), self.height / source.height())
        ratio = min(1.0, max(ratios) if self.cover else min(ratios))
        return QSize(max(1, round(source.width() * ratio)), max(1, round(source.height() * ratio)))


@dataclass(frozen=True)
class DecodedImage:
    image: QImage
    width: int  # of the original, after applying its orientation
    height: int
    format: str
    file_size: int
    ambient: QImage | None = None
    animation: bytes | None = None  # the original file, if it moves

    @property
    def memory(self) -> int:
        return self.image.sizeInBytes() + len(self.animation or b"")


def decode(data: bytes, spec: DecodeSpec | None) -> DecodedImage:
    """Decode at the size ``spec`` asks for, or at full size without one."""
    result = _decode_with_qt(data, spec) or _decode_with_gdk(data, spec)
    if result is None:
        raise UndecodableImage
    return result


def halved(image: QImage) -> list[QImage]:
    """``image`` followed by smaller copies, so zoomed-out views stay sharp and fast to draw."""
    levels = [image]
    while max(levels[-1].width(), levels[-1].height()) > 2048:
        size = levels[-1].size() / 2
        levels.append(_scaled(levels[-1], size))
    return levels


def file_extension(data: bytes) -> str:
    """The usual extension for a file, judged by its first bytes."""
    head = data[:16]
    if head.startswith(b"\xff\xd8"):
        return ".jpg"
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head.startswith(b"GIF8"):
        return ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head[4:8] == b"ftyp":
        return ".avif" if head[8:12] in (b"avif", b"avis") else ".heic"
    if head.startswith(b"BM"):
        return ".bmp"
    if head[:4] in (b"II*\0", b"MM\0*"):
        return ".tif"
    if head[:2] == b"\xff\x0a" or head[4:8] == b"JXL ":
        return ".jxl"
    return ".img"


def _decode_with_qt(data: bytes, spec: DecodeSpec | None) -> DecodedImage | None:
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    if not reader.canRead():
        return None
    name = reader.format().data().decode("ascii", "replace")
    if name in ("svg", "svgz"):  # the server never sends it, and it can reference other files
        return None
    animated = reader.supportsAnimation() and reader.imageCount() > 1
    stored = reader.size()
    # Set for every EXIF orientation that swaps width and height.
    quarter_turn = QImageIOHandler.Transformation.TransformationRotate90
    sideways = bool(reader.transformation() & quarter_turn)
    if spec is not None and stored.isValid():
        upright = stored.transposed() if sideways else stored
        target = spec.target(upright)
        if target != upright:
            reader.setScaledSize(target.transposed() if sideways else target)
    image = reader.read()
    if image.isNull():
        log.info("Qt could not decode a %s file: %s", name, reader.errorString())
        return None
    original = (stored.transposed() if sideways else stored) if stored.isValid() else image.size()
    return _finish(image, original, name, data, spec, animated)


def _decode_with_gdk(data: bytes, spec: DecodeSpec | None) -> DecodedImage | None:
    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError):
        return None
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(data)
        loader.close()
        pixbuf = loader.get_pixbuf().apply_embedded_orientation()
        name = loader.get_format().get_name()
    except (GLib.Error, AttributeError):
        return None
    layout = (
        QImage.Format.Format_RGBA8888 if pixbuf.get_has_alpha() else QImage.Format.Format_RGB888
    )
    # copy() because QImage only borrows the pixels it is given.
    image = QImage(
        pixbuf.get_pixels(),
        pixbuf.get_width(),
        pixbuf.get_height(),
        pixbuf.get_rowstride(),
        layout,
    ).copy()
    original = image.size()
    if spec is not None and spec.target(original) != original:
        image = _scaled(image, spec.target(original))
    return _finish(image, original, name, data, spec, animated=False)


def _finish(
    image: QImage,
    original: QSize,
    name: str,
    data: bytes,
    spec: DecodeSpec | None,
    animated: bool,
) -> DecodedImage:
    space = image.colorSpace()
    srgb = QColorSpace(QColorSpace.NamedColorSpace.SRgb)
    if space.isValid() and space != srgb:
        image.convertToColorSpace(srgb)  # works in place
    # The formats QPainter draws fastest.
    image.convertTo(
        QImage.Format.Format_ARGB32_Premultiplied
        if image.hasAlphaChannel()
        else QImage.Format.Format_RGB32
    )
    return DecodedImage(
        image=image,
        width=original.width(),
        height=original.height(),
        format=name.upper().replace("JPG", "JPEG"),
        file_size=len(data),
        ambient=_ambient(image) if spec is not None and spec.ambient else None,
        animation=data if animated else None,
    )


def _ambient(image: QImage) -> QImage:
    """A dim, heavily blurred version. Shrinking and enlarging in steps does the blurring."""
    tiny = image.size().scaled(_AMBIENT_SIZE, _AMBIENT_SIZE, Qt.AspectRatioMode.KeepAspectRatio)
    tiny = tiny.expandedTo(QSize(1, 1))
    blurred = _scaled(image, tiny).convertToFormat(QImage.Format.Format_RGB32)
    for _ in range(4):
        blurred = _scaled(blurred, blurred.size() * 2)
    painter = QPainter(blurred)
    painter.fillRect(blurred.rect(), QColor(0, 0, 0, 150))
    painter.end()
    return blurred


def _scaled(image: QImage, size: QSize) -> QImage:
    return image.scaled(
        size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
