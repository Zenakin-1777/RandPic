from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from conftest import png
from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QSize
from PyQt6.QtGui import QColor, QColorSpace, QImage

from randpic.imaging.decoder import (
    DecodeSpec,
    UndecodableImage,
    decode,
    file_extension,
    halved,
)


def encode(image: QImage, kind: str) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, kind)
    return bytes(data)


def test_fit_and_cover_sizes():
    wide = QSize(4000, 2000)
    assert DecodeSpec(1000, 1000).target(wide) == QSize(1000, 500)
    assert DecodeSpec(1000, 1000, cover=True).target(wide) == QSize(2000, 1000)
    assert DecodeSpec(9000, 9000).target(wide) == wide  # never enlarged
    assert DecodeSpec.original().target(wide) == wide


def test_decoding_shrinks_but_reports_the_original_size():
    result = decode(png(800, 400), DecodeSpec(200, 200))
    assert result.image.size() == QSize(200, 100)
    assert (result.width, result.height, result.format) == (800, 400, "PNG")


def test_exif_orientation(tmp_path):
    """Orientation 6 means the camera was turned: 90 x 60 stored, shown as 60 x 90."""
    image = QImage(90, 60, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    for x in range(45):  # the stored left half ends up on top
        for y in range(60):
            image.setPixelColor(x, y, QColor("blue"))
    jpeg = encode(image, "JPEG")
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"
    turned = jpeg[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + jpeg[2:]
    result = decode(turned, DecodeSpec(20, 30))
    assert (result.width, result.height) == (60, 90)
    assert result.image.size() == QSize(20, 30)
    assert result.image.pixelColor(10, 4).blue() > 200
    assert result.image.pixelColor(10, 26).red() > 200


def test_colour_profiles_are_converted():
    """Wide-gamut photos, as phones take them, must not look dull or fail."""
    image = QImage(40, 40, QImage.Format.Format_RGB32)
    image.fill(QColor(200, 60, 60))
    image.setColorSpace(QColorSpace(QColorSpace.NamedColorSpace.DisplayP3))
    shown = decode(encode(image, "PNG"), DecodeSpec(20, 20)).image.pixelColor(10, 10)
    assert shown.red() > 210
    assert shown.green() < 55


def test_animation_is_recognised(tmp_path):
    frames = []
    for shade in (0, 255):
        path = tmp_path / f"{shade}.png"
        path.write_bytes(png(20, 20, shade))
        frames.append(str(path))
    gif = tmp_path / "a.gif"
    subprocess.run(["convert", "-delay", "10", *frames, str(gif)], check=True)
    assert decode(gif.read_bytes(), None).animation is not None
    assert decode(png(20, 20), None).animation is None


def test_avif_through_gdk(tmp_path: Path):
    source, target = tmp_path / "a.png", tmp_path / "a.avif"
    source.write_bytes(png(64, 48))
    try:
        subprocess.run(["avifenc", source, target], check=True, capture_output=True)
    except FileNotFoundError:
        pytest.skip("needs avifenc")
    result = decode(target.read_bytes(), DecodeSpec(32, 32))
    assert (result.width, result.height) == (64, 48)
    assert result.image.size() == QSize(32, 24)


@pytest.mark.parametrize("data", [b"", b"hello", b"\xff\xd8broken", b"<svg xmlns='x'/>"])
def test_rubbish_is_refused(data):
    with pytest.raises(UndecodableImage):
        decode(data, DecodeSpec(10, 10))


def test_halved_levels():
    image = QImage(5000, 3000, QImage.Format.Format_RGB32)
    assert [level.width() for level in halved(image)] == [5000, 2500, 1250]


def test_extensions():
    assert file_extension(png(1, 1)) == ".png"
    assert file_extension(b"\xff\xd8\xff\xe0") == ".jpg"
    assert file_extension(b"RIFF\0\0\0\0WEBPVP8 ") == ".webp"
    assert file_extension(b"\0\0\0\x20ftypavif") == ".avif"
    assert file_extension(b"\0\0\0\x20ftypheic") == ".heic"
