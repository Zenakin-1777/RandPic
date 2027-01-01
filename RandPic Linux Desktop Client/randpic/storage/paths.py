"""Where files live, following the XDG base directory specification."""

from __future__ import annotations

import os
from pathlib import Path

from randpic import APP_ID


def _base(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    root = Path(value) if value.startswith("/") else Path.home() / fallback
    return root / APP_ID


def config_file() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / "config.json"


def image_cache_dir() -> Path:
    return _base("XDG_CACHE_HOME", ".cache") / "images"


def opened_dir() -> Path:
    """Copies handed to other programs. Emptied at every start."""
    return _base("XDG_CACHE_HOME", ".cache") / "opened"


def wallpaper_dir() -> Path:
    return _base("XDG_DATA_HOME", ".local/share") / "wallpaper"
