from __future__ import annotations

import json
import os
import stat

import pytest

from randpic.core.disk_cache import DiskCache
from randpic.core.models import Playlist, Source
from randpic.storage import app_lock
from randpic.storage.config_store import ConfigStore
from randpic.storage.settings import Settings


def test_config_round_trip(tmp_path):
    path = tmp_path / "randpic" / "config.json"
    store = ConfigStore(path)
    playlist = Playlist("Trips", (Source("A", 3, 2), Source("B")), session_id="ab", position=4)
    store.save_playlist(playlist)
    store.update(settings=Settings(prefetch=12), lock=app_lock.create("pass", 1000))
    again = ConfigStore(path).config
    assert again == store.config
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    # The playlist format is the one the client specification gives in section 8.
    saved = json.loads(path.read_text())["playlists"][0]
    assert saved["sources"] == [
        {"scope": "A", "media": "image", "startPage": 3, "pageCount": 2},
        {"scope": "B", "media": "image", "startPage": 0}]  # fmt: skip
    assert saved["sessionId"] == "ab"


def test_saving_a_playlist_again_keeps_its_place(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    first, second = Playlist("One", (Source("A"),)), Playlist("Two", (Source("B"),))
    store.save_playlist(first)
    store.save_playlist(second)
    store.save_playlist(first.without_session())
    assert [p.name for p in store.config.playlists] == ["One", "Two"]


def test_damaged_config_is_set_aside(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ not json")
    assert ConfigStore(path).config.playlists == ()
    assert (tmp_path / "config.damaged.json").exists()


def test_invalid_settings_fall_back():
    settings = Settings.from_json(
        {"prefetch": 99, "columns": "2", "theme": "pink", "keep_awake": 1, "unknown": 1}
    )
    assert settings == Settings(prefetch=30)


def test_password_and_growing_delays():
    clock = [1000.0]
    state = app_lock.create("correct", 1000)
    assert app_lock.attempt(state, "correct")[0]
    delays = []
    for _ in range(12):
        ok, state = app_lock.attempt(state, "wrong", lambda: clock[0])
        assert not ok
        delay = app_lock.seconds_until_allowed(state, lambda: clock[0])
        delays.append(delay)
        if delay:  # even the right password has to wait
            assert not app_lock.attempt(state, "correct", lambda: clock[0])[0]
        clock[0] += delay
    assert delays == [0, 0, 0, 5, 10, 20, 40, 80, 160, 300, 300, 300]
    ok, state = app_lock.attempt(state, "correct", lambda: clock[0])
    assert ok
    assert state.failures == 0


def test_setting_the_clock_back_cannot_lock_out_for_longer_than_the_cap():
    state = app_lock.LockState("00", "00", 1, 10, locked_until=10_000.0)
    assert app_lock.seconds_until_allowed(state, lambda: 0.0) == app_lock.MAX_DELAY_SECONDS


def test_short_passwords_are_refused():
    with pytest.raises(ValueError):
        app_lock.create("abc")


def test_cache_drops_the_least_recently_used(tmp_path):
    cache = DiskCache(tmp_path / "images", 1000)
    for index, name in enumerate("abc"):
        cache.put(name, bytes(300))
        os.utime(cache._path(name), (index, index))
    assert cache.get("a") is not None  # now the newest
    cache.put("d", bytes(300))
    assert not cache.contains("b")
    assert cache.contains("a")
    assert cache.size() <= 1000
    cache.clear()
    assert cache.size() == 0


def test_cache_can_be_turned_off(tmp_path):
    cache = DiskCache(tmp_path / "images", 0)
    cache.put("a", b"x")
    assert not cache.enabled
    assert cache.get("a") is None
