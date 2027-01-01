"""Setting the desktop background on Cinnamon, MATE and GNOME-based desktops."""

from __future__ import annotations

import os
import time
from pathlib import Path

# XDG_CURRENT_DESKTOP entry -> settings schema, keys to set, whether they take a URI
_SCHEMAS = {
    "x-cinnamon": ("org.cinnamon.desktop.background", ("picture-uri",), True),
    "cinnamon": ("org.cinnamon.desktop.background", ("picture-uri",), True),
    "mate": ("org.mate.background", ("picture-filename",), False),
    "gnome": ("org.gnome.desktop.background", ("picture-uri", "picture-uri-dark"), True),
}


def _settings():
    try:
        from gi.repository import Gio
    except ImportError:
        return None
    source = Gio.SettingsSchemaSource.get_default()
    for desktop in os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":"):
        if desktop in _SCHEMAS:
            schema, keys, as_uri = _SCHEMAS[desktop]
            if source and source.lookup(schema, True):
                return Gio.Settings.new(schema), keys, as_uri
    return None


def supported() -> bool:
    return _settings() is not None


def set_wallpaper(data: bytes, extension: str, directory: Path) -> None:
    """Store the image permanently and make it the background. Raises ``OSError`` on failure."""
    found = _settings()
    if found is None:
        raise OSError("This desktop's background can't be changed from here.")
    settings, keys, as_uri = found
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    previous = list(directory.iterdir())
    # A new name each time; desktops ignore a change to the same file.
    path = directory / f"wallpaper-{time.time_ns()}{extension}"
    path.write_bytes(data)
    for key in keys:
        if key in settings.list_keys():
            settings.set_string(key, path.as_uri() if as_uri else str(path))
    settings.sync()
    for old in previous:
        old.unlink(missing_ok=True)
