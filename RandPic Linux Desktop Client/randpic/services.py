"""The long-lived objects the screens share, and how they are connected."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from randpic.core.client import ImgServeClient
from randpic.core.disk_cache import DiskCache
from randpic.core.tasks import WorkerPool
from randpic.desktop.qt_bridge import MainThread, QtScheduler
from randpic.imaging.loader import ImageLoader
from randpic.storage import paths
from randpic.storage.config_store import ConfigStore
from randpic.storage.secret_store import SecretStore
from randpic.storage.settings import Settings
from randpic.video.library import VideoLibrary

_MB = 1024 * 1024


class Services(QObject):
    settings_changed = pyqtSignal()
    connection_changed = pyqtSignal()

    def __init__(self, store: ConfigStore, secrets: SecretStore) -> None:
        super().__init__()
        self.store = store
        self.secrets = secrets
        self.main_thread = MainThread(self)
        self.scheduler = QtScheduler(self)
        self.tasks = WorkerPool("api", 3, self.main_thread.dispatch)
        self.disk = DiskCache(paths.image_cache_dir(), self.settings.disk_cache_mb * _MB)
        self.client: ImgServeClient | None = None
        self.loader: ImageLoader | None = None
        self.videos: VideoLibrary | None = None

    @property
    def settings(self) -> Settings:
        return self.store.config.settings

    @property
    def configured(self) -> bool:
        return self.client is not None

    def change_settings(self, **changes: Any) -> None:
        before = self.settings
        self.store.update(settings=replace(before, **changes))
        if self.settings == before:
            return
        if self.settings.disk_cache_mb != before.disk_cache_mb:
            limit = self.settings.disk_cache_mb * _MB
            self.tasks.submit(lambda _: self.disk.set_limit(limit))
        self.settings_changed.emit()

    def open_connection(self, on_done: Callable[[], None]) -> None:
        """Read the secret from the keyring and connect. The keyring may ask to be unlocked."""

        def loaded(secret: str | None) -> None:
            self._connect(secret)
            on_done()

        self.tasks.submit(lambda _: self.secrets.load(), loaded, lambda _: on_done())

    def save_connection(self, address: str, secret: str, on_done: Callable[[bool], None]) -> None:
        """Remember a new address, and a new secret unless it is empty.

        ``on_done`` receives whether the secret will survive closing the app.
        """

        def work(_: object) -> tuple[str | None, bool]:
            stored = self.secrets.save(secret) if secret else True
            return secret or self.secrets.load(), stored and self.secrets.persistent

        def saved(result: tuple[str | None, bool]) -> None:
            self.change_settings(server_address=address)
            self._connect(result[0])
            on_done(result[1])

        self.tasks.submit(work, saved)

    def disconnect_server(self) -> None:
        if self.loader:
            self.loader.close()
        if self.videos:
            self.videos.close()
        if self.client:
            self.client.close()
        self.loader = self.videos = self.client = None

    def erase_everything(self) -> None:
        """Forget settings, secret, playlists, password and stored images on this computer."""
        self.disconnect_server()
        self.store.erase()

        def work(_: object) -> None:
            self.secrets.erase()
            self.disk.clear()

        self.tasks.submit(work)
        self.settings_changed.emit()
        self.connection_changed.emit()

    def shut_down(self) -> None:
        """Give the last position report a moment to reach the server, then stop everything."""
        self.main_thread.close()
        self.tasks.drain(2.0)
        self.disconnect_server()
        self.tasks.close()

    def _connect(self, secret: str | None) -> None:
        self.disconnect_server()
        if secret and self.settings.server_address:
            self.client = ImgServeClient(self.settings.server_address, secret)
            self.loader = ImageLoader(self.client, self.disk, self.main_thread.dispatch)
            self.videos = VideoLibrary(self.client, self.main_thread.dispatch)
        self.connection_changed.emit()
