"""Videos below the interface: what is sent, and reading a remote file through a bad network."""

from __future__ import annotations

import threading

import pytest
from conftest import DATA

from randpic.core.errors import ApiError, Cancelled, ImgServeError
from randpic.core.models import Library, Media, Playlist, Scope, Source
from randpic.core.remote_file import Head, RemoteFile
from randpic.ui.saving import save_video, save_video_as, video_extension

LONG = (DATA / "long.webm").read_bytes()
VIDEOS = Source("Clips", media=Media.VIDEO)


@pytest.fixture
def url(videos, client):
    """The address of "long.webm"."""
    session = client.create_session((VIDEOS,))
    items = client.items(session.session_id, 0, 10)
    assert {item.media for item in items} == {Media.VIDEO}
    return next(item.url for item in items if item.id == 1)


def test_media_is_only_named_when_it_must_be():
    # imgserve 1.1 refuses requests with fields it doesn't know.
    assert Source("A").to_api() == {"scope": "A", "start_page": 0}
    assert Source("A", 1, 2, Media.VIDEO).to_api() == {
        "scope": "A", "start_page": 1, "page_count": 2, "media": "video",
    }  # fmt: skip


def test_playlists_from_before_videos_hold_images():
    assert Source.from_json({"scope": "A", "startPage": 2}) == Source("A", 2)
    source = Source("A", 1, 3, Media.VIDEO)
    assert Source.from_json(source.to_json()) == source


def test_descriptions():
    video = Media.VIDEO
    assert Playlist("P", (Source("A"), Source("A", media=video))).describe() == (
        "A (images and videos)"
    )
    mixed = Playlist("P", (Source("A", 1, 3), Source("A", media=video), Source("B")))
    assert mixed.describe() == "A (pages 2–4), A (videos), B"
    assert mixed.has_videos


def test_old_and_new_servers(videos, server, client):
    library = client.library()
    assert library.supports_videos and library.max_sources == 32
    assert library.total(Media.VIDEO) == 4
    server.library.video_support = False
    library = client.library()
    assert not library.supports_videos and library.max_sources == 16
    assert library.total(Media.VIDEO) == 0
    assert client.create_session((Source("Landscapes"),)).total == 250
    with pytest.raises(ApiError, match=r"need imgserve 1\.2"):
        client.create_session((VIDEOS,))


def test_a_folder_of_videos_only():
    data = {"name": "A", "count": 0, "pages": 0, "videos": {"count": 1, "pages": 1}}
    scope = Scope.from_api(data)
    assert scope.pool(Media.VIDEO).count == 1
    assert Library(1000, False, (scope,)).total(Media.VIDEO) == 1


def test_reading_and_seeking(client, server, url):
    file = RemoteFile(client, url)
    assert file.size == len(LONG)
    assert _read_all(file) == LONG
    assert file.read(10) == b""
    file.seek(5000)
    assert file.read(100) == LONG[5000:5100][: len(LONG[5000:5100])]
    file.close()
    requests = [path for _, path in server.library.log if "/videos/" in path]
    assert len(requests) == 2  # one from the start, one after going back


def test_the_start_loaded_ahead_is_used(client, server, url):
    file = RemoteFile(client, url, Head(LONG[:4000], len(LONG)))
    server.library.log.clear()
    assert file.size == len(LONG)
    assert file.read(4000) == LONG[:4000]
    assert not server.library.log
    assert LONG[:4000] + _read_all(file) == LONG


def test_dropped_connections_are_continued(client, server, url, tmp_path):
    server.library.drop_video_after = 3000
    file = RemoteFile(client, url)
    assert _read_all(file) == LONG
    file.close()
    path, new = save_video(client, url, tmp_path / "out", "x", threading.Event(), lambda _: None)
    assert new and path.name == "x.webm" and path.read_bytes() == LONG


def test_a_server_that_stays_away_is_reported(client, server, url):
    file = RemoteFile(client, url)
    file.read(100)
    file.close()
    server.library.secret = "z" * 64
    with pytest.raises(ImgServeError):
        _read_all(file)
    assert "secret" in str(file.error)


def test_a_rescan_is_noticed_while_playing(client, server, url):
    file = RemoteFile(client, url)
    file.read(100)
    file.close()
    server.library.rescan()
    with pytest.raises(ApiError):
        _read_all(file)
    assert file.error.is_gone


def test_cancelled_reads_stop(client, url):
    file = RemoteFile(client, url)
    file.read(10)
    file.cancel()
    with pytest.raises(Cancelled):
        _read_all(file)
    file.close()


def test_saving(client, server, url, tmp_path):
    seen = []
    never = threading.Event()
    first = save_video(client, url, tmp_path, "clip", never, seen.append)
    assert first == (tmp_path / "clip.webm", True)
    assert seen[-1] == 100
    assert save_video(client, url, tmp_path, "clip", never, seen.append)[1] is False
    (tmp_path / "clip.webm").write_bytes(b"something else")
    other, new = save_video(client, url, tmp_path, "clip", never, seen.append)
    assert new and other.name == "clip (2).webm"
    assert (tmp_path / "clip.webm").read_bytes() == b"something else"
    save_video_as(client, url, tmp_path / "clip.webm", never, seen.append)
    assert (tmp_path / "clip.webm").read_bytes() == LONG

    never.set()
    with pytest.raises(Cancelled):
        save_video(client, url, tmp_path, "new", never, seen.append)
    assert {path.name for path in tmp_path.glob("*.part")} == set()
    assert not list(tmp_path.glob(".randpic*"))


def test_extensions():
    assert video_extension("video/quicktime") == ".mov"
    assert video_extension("video/webm; codecs=vp9") == ".webm"
    assert video_extension("") == ".mp4"


def _read_all(file: RemoteFile) -> bytes:
    data = b""
    while chunk := file.read(1500):
        data += chunk
    return data
