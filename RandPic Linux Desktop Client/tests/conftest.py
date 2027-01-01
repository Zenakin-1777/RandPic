from __future__ import annotations

import os
import ssl
import struct
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1"

from fake_imgserve import FakeServer, Library  # noqa: E402

from randpic.core.client import ImgServeClient  # noqa: E402

SECRET = "s" * 64


def png(width: int, height: int, shade: int = 128) -> bytes:
    """A plain grey PNG, small enough to make hundreds of."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\0" + bytes([shade]) * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def media(tmp_path: Path) -> Path:
    """250 images in "Landscapes" and 30 in a folder whose name needs escaping."""
    root = tmp_path / "media"
    for name, count in (("Landscapes", 250), ("Käse & co", 30)):
        folder = root / name / "nested"
        folder.mkdir(parents=True)
        for number in range(count):
            (folder / f"{number:04}.png").write_bytes(png(64, 48, number % 256))
    return root


@pytest.fixture
def server(media: Path, tmp_path: Path):
    running = FakeServer(Library(media, SECRET, page_size=100), tmp_path / "tls")
    yield running
    running.close()


@pytest.fixture
def client(server: FakeServer):
    context = ssl.create_default_context(cafile=str(server.certificate))
    connected = ImgServeClient(server.address, SECRET, ssl_context=context)
    yield connected
    connected.close()
