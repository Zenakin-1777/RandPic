"""Writing images to the user's own folders."""

from __future__ import annotations

import itertools
from pathlib import Path

from PyQt6.QtCore import QStandardPaths

from randpic import APP_NAME


def default_folder() -> Path:
    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return Path(pictures or Path.home()) / APP_NAME


def save_copy(data: bytes, folder: Path, stem: str, extension: str) -> tuple[Path, bool]:
    """Write ``data`` without ever overwriting a different file.

    Returns the path, and whether a new file was written (False if it was already there).
    """
    folder.mkdir(parents=True, exist_ok=True)
    for number in itertools.count(1):
        name = f"{stem}{extension}" if number == 1 else f"{stem} ({number}){extension}"
        path = folder / name
        try:
            with path.open("xb") as file:
                file.write(data)
            return path, True
        except FileExistsError:
            if path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
                return path, False
    raise AssertionError("unreachable")
