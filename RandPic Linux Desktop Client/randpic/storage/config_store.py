"""One JSON file for everything that isn't secret: settings, playlists and the password hash."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from randpic.core.models import Playlist
from randpic.storage.app_lock import LockState
from randpic.storage.settings import Settings

log = logging.getLogger(__name__)

_VERSION = 1


@dataclass(frozen=True)
class Config:
    settings: Settings = field(default_factory=Settings)
    playlists: tuple[Playlist, ...] = ()
    last_playlist_id: str = ""
    lock: LockState | None = None
    window: str = ""  # Qt's saved geometry, base64


class ConfigStore:
    """Holds the current ``Config`` and writes every change to disk atomically."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._config = self._read()

    @property
    def config(self) -> Config:
        return self._config

    def update(self, **changes: Any) -> None:
        updated = replace(self._config, **changes)
        if updated != self._config:
            self._config = updated
            self._write()

    def playlist(self, playlist_id: str) -> Playlist | None:
        return next((p for p in self._config.playlists if p.id == playlist_id), None)

    def save_playlist(self, playlist: Playlist) -> None:
        """Replace the playlist with the same id, or add it at the end."""
        existing = self._config.playlists
        if any(p.id == playlist.id for p in existing):
            playlists = tuple(playlist if p.id == playlist.id else p for p in existing)
        else:
            playlists = (*existing, playlist)
        self.update(playlists=playlists)

    def delete_playlist(self, playlist_id: str) -> None:
        self.update(playlists=tuple(p for p in self._config.playlists if p.id != playlist_id))

    def erase(self) -> None:
        self._path.unlink(missing_ok=True)
        self._config = Config()

    def _read(self) -> Config:
        try:
            data = json.loads(self._path.read_text("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
        except FileNotFoundError:
            return Config()
        except (OSError, ValueError) as error:
            # Starting over silently would also drop the app password, so keep the old file.
            backup = self._path.with_suffix(".damaged.json")
            log.error("settings could not be read (%s); moved to %s", error, backup)
            with contextlib.suppress(OSError):
                os.replace(self._path, backup)
            return Config()
        playlists = []
        for entry in data.get("playlists") or ():
            try:
                playlists.append(Playlist.from_json(entry))
            except (KeyError, TypeError, ValueError):
                log.warning("skipped a playlist that could not be read")
        return Config(
            settings=Settings.from_json(data.get("settings")),
            playlists=tuple(playlists),
            last_playlist_id=str(data.get("lastPlaylistId") or ""),
            lock=LockState.from_json(data.get("lock")),
            window=str(data.get("window") or ""),
        )

    def _write(self) -> None:
        config = self._config
        data = {
            "version": _VERSION,
            "settings": config.settings.to_json(),
            "playlists": [playlist.to_json() for playlist in config.playlists],
            "lastPlaylistId": config.last_playlist_id,
            "lock": config.lock.to_json() if config.lock else None,
            "window": config.window,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle, temporary = tempfile.mkstemp(dir=self._path.parent, prefix=".config-")
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self._path)  # mkstemp created it readable by the owner only
        except OSError as error:
            log.error("settings could not be saved: %s", error)
