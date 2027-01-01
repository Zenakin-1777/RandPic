"""User preferences. Unknown or invalid stored values fall back to their defaults."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

CHOICES: dict[str, tuple[str, ...]] = {
    "theme": ("system", "light", "dark"),
    "scale_mode": ("fit", "fill", "actual"),
    "backdrop": ("black", "blur"),
    "crossfade": ("off", "auto", "always"),
    "wheel": ("navigate", "zoom"),
}

RANGES: dict[str, tuple[int, int]] = {
    "prefetch": (0, 30),
    "columns": (1, 3),
    "interval_seconds": (1, 600),
    "disk_cache_mb": (0, 100_000),
    "auto_lock_minutes": (0, 60),
}


@dataclass(frozen=True)
class Settings:
    server_address: str = ""

    prefetch: int = 8
    disk_cache_mb: int = 2048

    columns: int = 1
    scale_mode: str = "fit"
    enlarge_small: bool = True
    backdrop: str = "black"
    crossfade: str = "auto"
    interval_seconds: int = 6
    wheel: str = "navigate"
    click_left_goes_back: bool = True

    start_fullscreen: bool = True
    monitor: str = ""  # connector name such as "DP-1"; empty means the window's own monitor
    keep_awake: bool = True

    save_folder: str = ""  # empty means Pictures/RandPic
    theme: str = "system"

    auto_lock_minutes: int = 2  # after minimising; 0 turns it off
    lock_with_desktop: bool = True

    @classmethod
    def from_json(cls, data: Any) -> Settings:
        if not isinstance(data, dict):
            return cls()
        valid: dict[str, Any] = {}
        for item in fields(cls):
            value: Any = data.get(item.name)
            default: Any = item.default
            if type(value) is not type(default):
                continue
            if item.name in CHOICES and value not in CHOICES[item.name]:
                continue
            if item.name in RANGES:
                low, high = RANGES[item.name]
                value = min(max(value, low), high)
            valid[item.name] = value
        return cls(**valid)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)
