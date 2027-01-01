"""Writing images and videos to the user's own folders."""

from __future__ import annotations

import contextlib
import itertools
import os
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QStandardPaths

from randpic import APP_NAME
from randpic.core.client import ImgServeClient

_VIDEO_EXTENSIONS = {
    "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
    "video/x-matroska": ".mkv", "video/x-msvideo": ".avi", "video/mp2t": ".ts",
    "video/mpeg": ".mpg", "video/3gpp": ".3gp", "video/x-ms-wmv": ".wmv",
    "video/x-flv": ".flv", "video/ogg": ".ogv",
}  # fmt: skip


def default_folder() -> Path:
    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return Path(pictures or Path.home()) / APP_NAME


def video_extension(content_type: str) -> str:
    return _VIDEO_EXTENSIONS.get(content_type.partition(";")[0].strip().lower(), ".mp4")


def _names(folder: Path, stem: str, extension: str):
    for number in itertools.count(1):
        yield folder / (f"{stem}{extension}" if number == 1 else f"{stem} ({number}){extension}")


def save_copy(data: bytes, folder: Path, stem: str, extension: str) -> tuple[Path, bool]:
    """Write ``data`` without ever overwriting a different file.

    Returns the path, and whether a new file was written (False if it was already there).
    """
    folder.mkdir(parents=True, exist_ok=True)
    for path in _names(folder, stem, extension):
        try:
            with path.open("xb") as file:
                file.write(data)
            return path, True
        except FileExistsError:
            if path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
                return path, False
    raise AssertionError("unreachable")


def save_video(
    client: ImgServeClient,
    url: str,
    folder: Path,
    stem: str,
    cancelled: threading.Event,
    on_progress: Callable[[int], None],
) -> tuple[Path, bool]:
    """Like ``save_copy`` for a video, which is written while it arrives. Reports percent done.

    A file with the same name and size counts as the same video; comparing would mean loading it.
    """
    total, content_type = client.describe(url)
    extension = video_extension(content_type)
    folder.mkdir(parents=True, exist_ok=True)
    for path in _names(folder, stem, extension):
        if path.is_file() and path.stat().st_size == total:
            return path, False
        if not path.exists():
            break
    partial = _receive(client, url, folder, cancelled, on_progress)
    try:
        for path in _names(folder, stem, extension):
            try:
                os.link(partial, path)  # unlike renaming, never replaces a file
                return path, True
            except FileExistsError:
                continue
            except OSError:  # a file system without links, such as a USB stick
                if not path.exists():
                    os.replace(partial, path)
                    return path, True
    finally:
        partial.unlink(missing_ok=True)
    raise AssertionError("unreachable")


def save_video_as(
    client: ImgServeClient,
    url: str,
    path: Path,
    cancelled: threading.Event,
    on_progress: Callable[[int], None],
) -> Path:
    """Write a video to exactly ``path``, replacing what is there once all of it has arrived."""
    os.replace(_receive(client, url, path.parent, cancelled, on_progress), path)
    return path


def _receive(
    client: ImgServeClient,
    url: str,
    folder: Path,
    cancelled: threading.Event,
    on_progress: Callable[[int], None],
) -> Path:
    handle, name = tempfile.mkstemp(dir=folder, prefix=".randpic-", suffix=".part")
    reported = -1

    def progress(done: int, total: int) -> None:
        nonlocal reported
        percent = done * 100 // max(1, total)
        if percent != reported:
            reported = percent
            on_progress(percent)

    try:
        with os.fdopen(handle, "wb") as file:
            client.download_to(url, file, cancelled, progress)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(name, 0o666 & ~mask)  # temporary files are private; saved ones are ordinary
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(name)
        raise
    return Path(name)
