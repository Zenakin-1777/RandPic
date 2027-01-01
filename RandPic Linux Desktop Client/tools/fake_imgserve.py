#!/usr/bin/env python3
"""A small stand-in for imgserve v1.1, written from docs/API.md. For tests and local trials only.

    python3 tools/fake_imgserve.py --media ~/Pictures --port 8443

It serves HTTPS with a throwaway certificate and prints the address, the secret and the
SSL_CERT_FILE setting RandPic needs to trust it. Folders are listed once, at start or rescan.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import random
import re
import secrets
import ssl
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".heic": "image/heic", ".bmp": "image/bmp",
    ".tif": "image/tiff", ".tiff": "image/tiff",
}  # fmt: skip


@dataclass
class Session:
    sources: list[tuple[str, int]]
    entries: list[tuple[str, int]]
    cursor: int = 0


@dataclass
class Library:
    """Server state. Tests change it directly to provoke failures."""

    media: Path
    secret: str
    page_size: int = 1000
    auth_window: int = 60
    clock_offset: float = 0.0
    image_delay: float = 0.0
    proxy_mode: bool = False  # answer 502 like nginx instead of closing the connection
    scopes: dict[str, tuple[int, list[Path]]] = field(default_factory=dict)
    sessions: dict[str, Session] = field(default_factory=dict)
    nonces: set[str] = field(default_factory=set)
    log: list[tuple[str, str]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.rescan()

    def rescan(self) -> None:
        for folder in sorted(p for p in self.media.iterdir() if p.is_dir()):
            files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in TYPES)
            self.scopes[folder.name] = (time.time_ns(), files)

    def stale(self, session: Session) -> bool:
        return any(self.scopes[name][0] != generation for name, generation in session.sources)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    library: Library

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (ConnectionError, ssl.SSLError):
            self.close_connection = True

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self._serve()

    do_POST = do_PUT = do_DELETE = do_GET

    def _serve(self) -> None:
        library = self.library
        with library.lock:
            library.log.append((self.command, self.path))
        if not self._authentic():
            self.close_connection = True
            if library.proxy_mode:
                self._answer(502, b"<html>Bad Gateway</html>", "text/html")
            return
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        url = urlsplit(self.path)
        try:
            self._route(url.path, parse_qs(url.query), json.loads(body) if body else {})
        except Failure as failure:
            self._json(failure.status, {"error": failure.code, "message": failure.text})

    def _authentic(self) -> bool:
        stamp = self.headers.get("X-Img-Timestamp", "")
        nonce = self.headers.get("X-Img-Nonce", "")
        message = f"{self.command}\n{self.path}\n{stamp}\n{nonce}".encode()
        expected = hmac.new(self.library.secret.encode(), message, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, self.headers.get("X-Img-Signature", "")):
            return False
        now = time.time() + self.library.clock_offset
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", nonce) or not stamp.isdigit():
            return False
        with self.library.lock:
            if abs(now - int(stamp)) > self.library.auth_window or nonce in self.library.nonces:
                return False
            self.library.nonces.add(nonce)
        return True

    def _route(self, path: str, query: dict[str, list[str]], body: dict) -> None:
        library = self.library
        parts = [unquote(part) for part in path.strip("/").split("/")]
        match (self.command, *parts):
            case ("GET", "v1", "health"):
                self._json(200, {"status": "ok", "scopes": len(library.scopes), "scanning": False})
            case ("GET", "v1", "scopes"):
                scopes = [
                    {
                        "name": name, "count": len(files), "generation": generation,
                        "pages": -(-len(files) // library.page_size),
                        "scanned_at": "2026-12-01T03:00:00Z",
                    }
                    for name, (generation, files) in library.scopes.items()
                ]  # fmt: skip
                page = {"page_size": library.page_size, "scanning": False, "scopes": scopes}
                self._json(200, page)
            case ("POST", "v1", "sessions"):
                self._create(body)
            case ("POST", "v1", "rescan"):
                library.rescan()
                self._json(202, {"status": "started"})
            case ("GET", "v1", "sessions", key):
                session = self._session(key)
                self._json(200, {
                    "session_id": key, "total": len(session.entries), "cursor": session.cursor,
                    "sources": [{"scope": s, "generation": g} for s, g in session.sources],
                    "created_at": "2026-12-01T03:00:00Z", "stale": library.stale(session),
                })  # fmt: skip
            case ("DELETE", "v1", "sessions", key):
                library.sessions.pop(key, None)
                self._answer(204)
            case ("PUT", "v1", "sessions", key, "cursor"):
                session = self._session(key)
                if not 0 <= body["cursor"] <= len(session.entries):
                    raise Failure(400, "out_of_range", "cursor out of range")
                session.cursor = body["cursor"]
                self._answer(204)
            case ("GET", "v1", "sessions", key, "items"):
                self._items(key, int(query["offset"][0]), int(query.get("limit", ["100"])[0]))
            case ("GET", "v1", "images", scope, generation, number):
                self._image(scope, int(generation), int(number))
            case _:
                raise Failure(404, "not_found", "no such endpoint")

    def _session(self, key: str) -> Session:
        if key not in self.library.sessions:
            raise Failure(404, "session_not_found", "session not found")
        return self.library.sessions[key]

    def _create(self, body: dict) -> None:
        library, size = self.library, self.library.page_size
        sources = body.get("sources") or []
        if set(body) - {"sources"} or not 1 <= len(sources) <= 16:
            raise Failure(400, "bad_request", "1 to 16 sources are required")
        if len({source["scope"] for source in sources}) != len(sources):
            raise Failure(400, "duplicate_scope", "each folder may appear once")
        entries, used = [], []
        for source in sources:
            if source["scope"] not in library.scopes:
                raise Failure(404, "scope_not_found", f"unknown folder {source['scope']}")
            generation, files = library.scopes[source["scope"]]
            if not files:
                raise Failure(409, "empty_scope", "the folder has no images")
            start = source.get("start_page", 0) * size
            if start >= len(files):
                raise Failure(400, "page_out_of_range", "the start page is past the end")
            count = source.get("page_count")
            end = len(files) if count is None else min(len(files), start + count * size)
            entries += [(source["scope"], number) for number in range(start, end)]
            used.append((source["scope"], generation))
        random.shuffle(entries)
        key = secrets.token_hex(16)
        library.sessions[key] = Session(used, entries)
        self._json(201, {"session_id": key, "total": len(entries), "page_size": size})

    def _items(self, key: str, offset: int, limit: int) -> None:
        session = self._session(key)
        if self.library.stale(session):
            raise Failure(410, "session_stale", "the library was rescanned")
        if not 1 <= limit <= 500 or not 0 <= offset <= len(session.entries):
            raise Failure(400, "out_of_range", "offset or limit out of range")
        generations = dict(session.sources)
        items = [
            {
                "pos": offset + index, "scope": scope, "id": number,
                "url": f"/v1/images/{quote(scope, safe='')}/{generations[scope]}/{number}",
            }
            for index, (scope, number) in enumerate(session.entries[offset : offset + limit])
        ]  # fmt: skip
        page = {"session_id": key, "total": len(session.entries), "offset": offset, "items": items}
        self._json(200, page)

    def _image(self, scope: str, generation: int, number: int) -> None:
        current, files = self.library.scopes.get(scope, (0, []))
        if generation != current:
            raise Failure(410, "stale_generation", "the library was rescanned")
        if number >= len(files) or not files[number].exists():
            raise Failure(404, "not_found", "image not found")
        time.sleep(self.library.image_delay)
        self._answer(200, files[number].read_bytes(), TYPES[files[number].suffix.lower()])

    def _json(self, status: int, data: dict) -> None:
        self._answer(status, json.dumps(data).encode(), "application/json")

    def _answer(self, status: int, body: bytes = b"", content_type: str = "") -> None:
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Failure(Exception):
    def __init__(self, status: int, code: str, text: str) -> None:
        super().__init__(text)
        self.status, self.code, self.text = status, code, text


class FakeServer:
    """Runs a ``Library`` over HTTPS on localhost in the background."""

    def __init__(self, library: Library, certificate_dir: Path, port: int = 0) -> None:
        self.library = library
        self.certificate = make_certificate(certificate_dir)
        handler = type("BoundHandler", (Handler,), {"library": library})
        self._server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self._server.daemon_threads = True
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certificate, certificate_dir / "key.pem")
        self._server.socket = context.wrap_socket(
            self._server.socket, server_side=True, do_handshake_on_connect=False
        )
        self.address = f"https://localhost:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def make_certificate(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    certificate = directory / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
         "-nodes", "-days", "2", "-subj", "/CN=localhost",
         "-addext", "subjectAltName=DNS:localhost",
         "-keyout", str(directory / "key.pem"), "-out", str(certificate)],
        check=True, capture_output=True,
    )  # fmt: skip
    return certificate


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve local folders like imgserve would.")
    parser.add_argument("--media", type=Path, required=True, help="folder that holds the folders")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument("--delay", type=float, default=0.0, help="seconds added to every image")
    parser.add_argument("--secret", default=secrets.token_hex(32))
    options = parser.parse_args()
    library = Library(
        options.media.expanduser(), options.secret,
        page_size=options.page_size, image_delay=options.delay,
    )  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="fake-imgserve-") as directory:
        server = FakeServer(library, Path(directory), options.port)
        print(f"Address: {server.address}\nSecret:  {options.secret}\n")
        print(f"Start the app with: SSL_CERT_FILE={server.certificate} randpic", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.close()


if __name__ == "__main__":
    main()
