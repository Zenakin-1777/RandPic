from __future__ import annotations

import ssl
import threading
import time
from types import SimpleNamespace

import pytest

from randpic.core.client import ImgServeClient, normalise_address
from randpic.core.errors import (
    ApiError,
    AuthRejected,
    Cancelled,
    HostNotFound,
    TlsFailure,
    Unreachable,
)
from randpic.core.models import Source
from randpic.core.signing import SignedAuth, signature

SECRET = "s" * 64


def connect(server, secret=SECRET):
    context = ssl.create_default_context(cafile=str(server.certificate))
    return ImgServeClient(server.address, secret, ssl_context=context)


def test_known_answer_signature():
    """The vector from the client specification, section 3.1."""
    assert (
        signature(
            "k" * 32,
            "GET",
            "/v1/sessions/ab12/items?offset=0&limit=50",
            "1800000000",
            "a" * 16,
        )
        == "b253fbd85344207433c88e97423be8ba8d7d69ac7bb96cc3e6c8c2c2f3ea35f5"
    )


def test_secret_is_not_shown_by_repr():
    assert "s" * 8 not in repr(SignedAuth(SECRET))


def test_full_walk_through_the_api(client):
    library = client.library()
    assert {scope.name: scope.images.count for scope in library.folders_in()} == {
        "Landscapes": 250,
        "Käse & co": 30,
    }
    session = client.create_session((Source("Landscapes", 1, 1), Source("Käse & co")))
    assert session.total == 130
    items = client.items(session.session_id, 0, 500)
    assert [item.pos for item in items] == list(range(130))
    # A folder name that needs percent-encoding proves the signed target matches the wire.
    escaped = next(item for item in items if item.scope == "Käse & co")
    assert client.download(escaped.url).startswith(b"\x89PNG")
    client.save_cursor(session.session_id, 7)
    assert client.session(session.session_id).cursor == 7
    client.delete_session(session.session_id)
    with pytest.raises(ApiError) as missing:
        client.session(session.session_id)
    assert missing.value.is_missing


def test_every_attempt_uses_a_fresh_nonce(server):
    with pytest.raises(AuthRejected, match="wrong secret"):
        connect(server, "x" * 64).library()
    assert len(server.library.log) == 2  # one retry, in case an idle connection had closed
    connect(server).library()
    connect(server).library()
    assert len(server.library.nonces) == 2


def test_post_is_never_repeated(server):
    with pytest.raises(AuthRejected):
        connect(server, "x" * 64).create_session((Source("Landscapes"),))
    assert len(server.library.log) == 1


def test_proxy_date_tells_a_wrong_clock_from_a_wrong_secret(server, monkeypatch):
    server.library.proxy_mode = True
    with pytest.raises(AuthRejected, match="clock looks right"):
        connect(server, "x" * 64).library()
    ahead = SimpleNamespace(time=lambda: time.time() + 600)
    monkeypatch.setattr("randpic.core.client.time", ahead)
    with pytest.raises(AuthRejected, match="10 minutes ahead"):
        connect(server, "x" * 64).library()


def test_network_failures_are_told_apart(server):
    with pytest.raises(TlsFailure):
        ImgServeClient(server.address, SECRET).library()
    with pytest.raises(Unreachable):
        ImgServeClient("https://localhost:1", SECRET).library()


def test_unknown_host(monkeypatch):
    import socket

    def refuse(*_args, **_kwargs):
        raise socket.gaierror("no such host")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    monkeypatch.delenv("ALL_PROXY", raising=False)
    with pytest.raises(HostNotFound, match=r"nowhere\.example"):
        ImgServeClient("https://nowhere.example", SECRET).library()


def test_download_can_be_cancelled(client):
    session = client.create_session((Source("Landscapes"),))
    url = client.items(session.session_id, 0, 1)[0].url
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(Cancelled):
        client.download(url, cancelled)


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("images.example.com", "https://images.example.com"),
        (" https://images.example.com/ ", "https://images.example.com"),
        ("https://images.example.com:8443", "https://images.example.com:8443"),
    ],
)
def test_addresses_are_normalised(typed, expected):
    assert normalise_address(typed) == expected


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "http://images.example.com",
        "https://",
        "https://a.com/x",
        "https://u@a.com",
        "https://a:b",
    ],
)
def test_bad_addresses_are_rejected(typed):
    with pytest.raises(ValueError):
        normalise_address(typed)
