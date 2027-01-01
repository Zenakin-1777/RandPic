"""The signed HTTP client. One instance serves both API calls and image downloads."""

from __future__ import annotations

import email.utils
import logging
import socket
import ssl
import threading
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from randpic import APP_NAME, __version__
from randpic.core.errors import (
    ApiError,
    AuthRejected,
    Cancelled,
    HostNotFound,
    ImgServeError,
    TimedOut,
    TlsFailure,
    Unreachable,
)
from randpic.core.models import Item, Library, SessionInfo, Source
from randpic.core.signing import SignedAuth

log = logging.getLogger(__name__)

MAX_CONNECTIONS = 12
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_CHUNK = 64 * 1024
# What nginx answers when imgserve drops the connection behind it.
_PROXY_DROP_STATUSES = {502}


def normalise_address(text: str) -> str:
    """Return ``https://host[:port]`` or raise ``ValueError`` with a message for the user."""
    text = text.strip()
    if not text:
        raise ValueError("Enter the server address.")
    if "://" not in text:
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ValueError("That address isn't valid.") from None
    if parts.scheme.lower() != "https":
        raise ValueError("The address must start with https://")
    if not parts.hostname or any(c.isspace() for c in parts.netloc) or "@" in parts.netloc:
        raise ValueError("That address isn't valid.")
    if parts.path.strip("/") or parts.query or parts.fragment:
        raise ValueError("Enter only the server's address, without anything after it.")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"https://{host}" + (f":{port}" if port else "")


class ImgServeClient:
    """Typed calls to imgserve v1.1. Thread-safe; every method blocks."""

    def __init__(
        self, address: str, secret: str, *, ssl_context: ssl.SSLContext | None = None
    ) -> None:
        self.address = normalise_address(address)
        self._http = httpx.Client(
            base_url=self.address,
            auth=SignedAuth(secret),
            # The system trust store, so a private CA installed on the machine works.
            verify=ssl_context or ssl.create_default_context(),
            timeout=_TIMEOUT,
            # A redirect would change the signed address, so it is reported instead of followed.
            follow_redirects=False,
            limits=httpx.Limits(
                max_connections=MAX_CONNECTIONS, max_keepalive_connections=MAX_CONNECTIONS
            ),
            headers={"User-Agent": f"{APP_NAME}-Desktop/{__version__}"},
        )

    def close(self) -> None:
        self._http.close()

    # --- API -----------------------------------------------------------------------------

    def health(self) -> dict[str, Any]:
        return self._json("GET", "/v1/health")

    def library(self) -> Library:
        return _parse(Library.from_api, self._json("GET", "/v1/scopes"))

    def create_session(self, sources: tuple[Source, ...]) -> SessionInfo:
        body = {"sources": [source.to_api() for source in sources]}
        data = self._json("POST", "/v1/sessions", body)
        return _parse(lambda d: SessionInfo(str(d["session_id"]), int(d["total"])), data)

    def session(self, session_id: str) -> SessionInfo:
        data = self._json("GET", f"/v1/sessions/{session_id}")
        return _parse(
            lambda d: SessionInfo(
                str(d["session_id"]), int(d["total"]), int(d["cursor"]), bool(d["stale"])
            ),
            data,
        )

    def items(self, session_id: str, offset: int, limit: int) -> list[Item]:
        data = self._json("GET", f"/v1/sessions/{session_id}/items?offset={offset}&limit={limit}")
        return _parse(lambda d: [Item.from_api(entry) for entry in d["items"]], data)

    def save_cursor(self, session_id: str, cursor: int) -> None:
        self._send("PUT", f"/v1/sessions/{session_id}/cursor", {"cursor": cursor})

    def delete_session(self, session_id: str) -> None:
        self._send("DELETE", f"/v1/sessions/{session_id}")

    def rescan(self) -> None:
        self._send("POST", "/v1/rescan")

    def download(self, url: str, cancelled: threading.Event | None = None) -> bytes:
        """Fetch one image. Raises ``Cancelled`` soon after ``cancelled`` is set."""
        return self._send("GET", url, cancelled=cancelled).content

    # --- plumbing ------------------------------------------------------------------------

    def _json(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self._send(method, url, body)
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ImgServeError(
                "The server's answer wasn't understood. Is this the address of an imgserve server?"
            )
        return data

    def _send(
        self,
        method: str,
        url: str,
        body: dict[str, Any] | None = None,
        cancelled: threading.Event | None = None,
    ) -> httpx.Response:
        # A kept-alive connection can close just as it is reused, which looks the same as a
        # refusal. One more signed attempt separates the two; POST is never repeated.
        attempts = 1 if method == "POST" else 2
        while True:
            attempts -= 1
            try:
                return self._attempt(method, url, body, cancelled)
            except AuthRejected as error:
                if not attempts or error.clock_skew is not None:
                    raise

    def _attempt(
        self,
        method: str,
        url: str,
        body: dict[str, Any] | None,
        cancelled: threading.Event | None,
    ) -> httpx.Response:
        try:
            with self._http.stream(method, url, json=body) as response:
                chunks = []
                for chunk in response.iter_bytes(_CHUNK):
                    if cancelled is not None and cancelled.is_set():
                        raise Cancelled
                    chunks.append(chunk)
        except httpx.HTTPError as error:
            raise _translate(error, self._http.base_url.host) from error
        except RuntimeError as error:  # the client was closed while this call was waiting
            raise Cancelled from error
        content = b"".join(chunks)
        _check_status(response, content)
        return httpx.Response(response.status_code, content=content)


def _parse(build: Any, data: dict[str, Any]) -> Any:
    try:
        return build(data)
    except (KeyError, TypeError, ValueError) as error:
        raise ImgServeError(
            "The server's answer is missing something. It may be a different version."
        ) from error


def _check_status(response: httpx.Response, content: bytes) -> None:
    status = response.status_code
    if status < 300:
        return
    if status < 400:
        target = response.headers.get("Location", "another address")
        raise ApiError(status, "redirect", f"The server redirects to {target}. Use that address.")
    if status in _PROXY_DROP_STATUSES:
        raise AuthRejected(_clock_skew(response.headers.get("Date")))
    code = message = ""
    try:
        data = httpx.Response(status, content=content).json()
        code, message = str(data.get("error", "")), str(data.get("message", ""))
    except (ValueError, AttributeError):
        pass
    if message:
        message = message[0].upper() + message[1:]
        message += "" if message.endswith((".", "!", "?")) else "."
    raise ApiError(status, code, message)


def _clock_skew(date_header: str | None) -> float | None:
    """Seconds this computer is ahead of the proxy, from the ``Date`` it sent."""
    if not date_header:
        return None
    try:
        return time.time() - email.utils.parsedate_to_datetime(date_header).timestamp()
    except (TypeError, ValueError):
        return None


def _translate(error: httpx.HTTPError, host: str) -> ImgServeError:
    causes = list(_cause_chain(error))
    if any(isinstance(cause, ssl.SSLError) for cause in causes):
        return TlsFailure()
    if any(isinstance(cause, socket.gaierror) for cause in causes):
        return HostNotFound(host)
    if isinstance(error, httpx.TimeoutException):
        return TimedOut()
    if isinstance(error, (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)):
        return AuthRejected()
    return Unreachable()


def _cause_chain(error: BaseException | None) -> Any:
    seen = 0
    while error is not None and seen < 10:
        yield error
        error = error.__cause__ or error.__context__
        seen += 1
