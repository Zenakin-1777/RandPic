#!/usr/bin/env python3
"""A small stand-in for imgserve 1.3, written from docs/API.md. For tests and local trials only.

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
VIDEO_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
}  # fmt: skip
# A folder's images and its videos: (generation, files) for each kind.
Pools = dict[str, tuple[int, list[Path]]]


@dataclass
class Session:
    sources: list[tuple[str, str, int]]  # folder, kind, generation
    entries: list[tuple[str, str, int]]  # folder, kind, id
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
    video_support: bool = True  # False behaves like imgserve 1.1
    nested_scopes: bool = True  # False lists only top-level folders, as before 1.3
    drop_video_after: int = 0  # end each video answer after this many bytes, like a bad network
    proxy_mode: bool = False  # answer 502 like nginx instead of closing the connection
    scopes: dict[str, Pools] = field(default_factory=dict)
    sessions: dict[str, Session] = field(default_factory=dict)
    nonces: set[str] = field(default_factory=set)
    log: list[tuple[str, str]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.rescan()

    def rescan(self) -> None:
        for folder in sorted(p for p in self.media.iterdir() if p.is_dir()):
            files = sorted((p for p in folder.rglob("*") if p.is_file()), key=lambda p: p.parts)
            self.scopes[folder.name] = {
                media: (time.time_ns(), [p for p in files if p.suffix.lower() in types])
                for media, types in (("image", TYPES), ("video", VIDEO_TYPES))
            }

    def files(self, scope: str, media: str = "image") -> list[Path]:
        return self.scopes[scope][media][1]

    def folders(self) -> list[str]:
        """All folders with files in them, by path."""
        found = set(self.scopes)
        if self.nested_scopes:
            for root, pools in self.scopes.items():
                for _, files in pools.values():
                    for file in files:
                        inside = file.parent.relative_to(self.media / root)
                        found |= {
                            "/".join((root, *inside.parts[:depth]))
                            for depth in range(len(inside.parts) + 1)
                        }
        return sorted(found, key=lambda path: path.split("/"))

    def ids(self, folder: str, media: str) -> list[int]:
        """The numbers of a folder's files in the pool of its top-level folder."""
        inside = self.media / folder
        files = self.files(folder.partition("/")[0], media)
        return [number for number, file in enumerate(files) if file.is_relative_to(inside)]

    def stale(self, session: Session) -> bool:
        return any(
            self.scopes[name][media][0] != generation for name, media, generation in session.sources
        )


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
                scopes = []
                for name in library.folders():
                    scope = {"name": name, **self._pool(name, "image")}
                    if library.video_support:
                        scope["videos"] = self._pool(name, "video")
                    scopes.append(scope)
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
                    "sources": [
                        {"scope": s, "media": m, "generation": g} for s, m, g in session.sources
                    ],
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
            case ("GET", "v1", "videos", scope, generation, number) if library.video_support:
                self._video(scope, int(generation), int(number))
            case _:
                raise Failure(404, "not_found", "no such endpoint")

    def _pool(self, folder: str, media: str) -> dict:
        generation, _ = self.library.scopes[folder.partition("/")[0]][media]
        count = len(self.library.ids(folder, media))
        return {
            "count": count, "generation": generation,
            "pages": -(-count // self.library.page_size),
            "scanned_at": "2026-12-01T03:00:00Z",
        }  # fmt: skip

    def _session(self, key: str) -> Session:
        if key not in self.library.sessions:
            raise Failure(404, "session_not_found", "session not found")
        return self.library.sessions[key]

    def _create(self, body: dict) -> None:
        library, size = self.library, self.library.page_size
        sources = body.get("sources") or []
        most = 32 if library.video_support else 16
        if set(body) - {"sources"} or not 1 <= len(sources) <= most:
            raise Failure(400, "bad_request", f"1 to {most} sources are required")
        known = {"scope", "start_page", "page_count"}
        if library.video_support:
            known.add("media")
        if any(set(source) - known for source in sources):
            raise Failure(400, "bad_request", "unknown field")
        if len({(s["scope"], s.get("media", "image")) for s in sources}) != len(sources):
            raise Failure(400, "duplicate_scope", "each folder may appear once per kind")
        entries, used = set(), set()  # a file in two chosen folders counts once
        folders = library.folders()
        for source in sources:
            if source["scope"] not in folders:
                raise Failure(404, "scope_not_found", f"unknown folder {source['scope']}")
            media = source.get("media", "image")
            root = source["scope"].partition("/")[0]
            ids = library.ids(source["scope"], media)
            if not ids:
                raise Failure(409, "empty_scope", f"the folder has no {media}s")
            start = source.get("start_page", 0) * size
            if start >= len(ids):
                raise Failure(400, "page_out_of_range", "the start page is past the end")
            count = source.get("page_count")
            end = None if count is None else start + count * size
            entries |= {(root, media, number) for number in ids[start:end]}
            used.add((root, media, library.scopes[root][media][0]))
        entries, used = sorted(entries), sorted(used)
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
        generations = {(scope, media): number for scope, media, number in session.sources}
        items = []
        for index, (scope, media, number) in enumerate(session.entries[offset : offset + limit]):
            place = f"{quote(scope, safe='')}/{generations[scope, media]}/{number}"
            item = {"pos": offset + index, "scope": scope, "id": number}
            item["url"] = f"/v1/{media}s/{place}"
            if self.library.video_support:
                item["media"] = media
            if self.library.nested_scopes:
                file = self.library.files(scope, media)[number]
                item["folder"] = file.parent.relative_to(self.library.media).as_posix()
            items.append(item)
        page = {"session_id": key, "total": len(session.entries), "offset": offset, "items": items}
        self._json(200, page)

    def _image(self, scope: str, generation: int, number: int) -> None:
        path = self._file("image", scope, generation, number)
        time.sleep(self.library.image_delay)
        self._answer(200, path.read_bytes(), TYPES[path.suffix.lower()])

    def _file(self, media: str, scope: str, generation: int, number: int) -> Path:
        current, files = self.library.scopes.get(scope, {}).get(media, (0, []))
        if generation != current:
            raise Failure(410, "stale_generation", "the library was rescanned")
        if number >= len(files) or not files[number].exists():
            raise Failure(404, "not_found", f"{media} not found")
        return files[number]

    def _video(self, scope: str, generation: int, number: int) -> None:
        """Answers one range, as the server does. RandPic never asks for a whole video at once."""
        path = self._file("video", scope, generation, number)
        data = path.read_bytes()
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(wanted[1]) if wanted else 0
        end = min(int(wanted[2]) + 1 if wanted and wanted[2] else len(data), len(data))
        self.send_response(206 if wanted and start < len(data) else 416 if wanted else 200)
        self.send_header("Content-Type", VIDEO_TYPES[path.suffix.lower()])
        self.send_header("Content-Range", f"bytes {start}-{end - 1}/{len(data)}")
        self.send_header("Content-Length", str(max(0, end - start)))
        self.end_headers()
        limit = self.library.drop_video_after
        if limit and end - start > limit:
            self.close_connection = True
            end = start + limit
        self.wfile.write(data[start:end])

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
