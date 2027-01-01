#!/usr/bin/env python3
"""Production-ready Python client for imgserve v1 API."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import json
import os
import secrets
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class ImgserveError(Exception):
    """Base error for imgserve client failures."""


class StaleSessionError(ImgserveError):
    """Raised when the server returns HTTP 410 (generation changed after rescan)."""


class ApiHttpError(ImgserveError):
    """Raised on non-2xx/304/410 HTTP responses."""

    def __init__(self, status_code: int, code: str, message: str, raw_body: str = "") -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.raw_body = raw_body
        super().__init__(f"HTTP {status_code} ({code}): {message}")


@dataclass
class ScopeInfo:
    name: str
    count: int
    pages: int
    generation: int
    scanned_at: str


@dataclass
class SessionInfo:
    session_id: str
    scope: str
    generation: int
    total: int
    start_page: int
    page_count: int
    page_size: int
    created_at: str
    cursor: int = 0
    stale: bool = False


@dataclass
class SessionItem:
    pos: int
    item_id: int
    url: str


@dataclass
class ImagePayload:
    content: bytes
    content_type: str
    etag: str
    last_modified: str
    status_code: int  # 200, 206, or 304


def normalize_request_uri(path_and_query: str) -> str:
    """Ensure REQUEST_URI matches the exact path + ?query sent on the wire."""
    if not path_and_query.startswith("/"):
        path_and_query = "/" + path_and_query
    parsed = urlsplit(path_and_query)
    encoded_path = quote(parsed.path, safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        return f"{encoded_path}?{parsed.query}"
    return encoded_path


class HmacSigner:
    """Signs requests using HMAC-SHA256 over METHOD\\nREQUEST_URI\\nTIMESTAMP\\nNONCE."""

    def __init__(self, secret: str | bytes) -> None:
        if isinstance(secret, bytes):
            secret_str = secret.decode("utf-8").strip()
        else:
            secret_str = secret.strip()
        if not secret_str:
            raise ValueError("Shared secret must not be empty")
        self._key_bytes = secret_str.encode("utf-8")

    def build_headers(self, method: str, request_uri: str, timestamp: Optional[int] = None) -> Dict[str, str]:
        ts = str(int(time.time()) if timestamp is None else timestamp)
        nonce = secrets.token_hex(16)  # 32 lowercase hex chars [0-9a-f]
        canonical = f"{method.upper()}\n{request_uri}\n{ts}\n{nonce}"
        signature = hmac.new(
            self._key_bytes,
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return {
            "X-Img-Timestamp": ts,
            "X-Img-Nonce": nonce,
            "X-Img-Signature": signature,
        }


class ImgserveClient:
    """Thread-safe / pooled HTTP client for imgserve v1."""

    def __init__(
        self,
        base_url: str,
        secret: str | bytes,
        *,
        timeout: float | Tuple[float, float] = (5.0, 120.0),
        max_retries: int = 2,
        pool_connections: int = 16,
        pool_maxsize: int = 32,
        user_agent: str = "imgserve-python-client/1.0",
    ) -> None:
        clean_base = base_url.strip().rstrip("/")
        if not clean_base:
            raise ValueError("base_url must not be empty")
        self.base_url = clean_base
        self.signer = HmacSigner(secret)
        self.timeout = timeout

        self._session = requests.Session()
        # Note: Do NOT auto-retry non-idempotent POST/PUT/DELETE with the same nonce;
        # only retry safe transport/5xx errors on GET/HEAD with fresh nonces per attempt.
        retry = Retry(
            total=max_retries,
            connect=max_retries,
            read=max_retries,
            status=max_retries,
            status_forcelist=(502, 503, 504),
            allowed_methods=frozenset({"GET", "HEAD"}),
            backoff_factor=0.25,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(
            pool_connections=pool_connections,
            pool_maxsize=pool_maxsize,
            max_retries=retry,
        )
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)
        self._session.headers.update({"User-Agent": user_agent})

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "ImgserveClient":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path_and_query: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
        stream: bool = False,
        allow_304: bool = False,
    ) -> requests.Response:
        request_uri = normalize_request_uri(path_and_query)
        headers = self.signer.build_headers(method, request_uri)
        if extra_headers:
            headers.update(extra_headers)

        data: Optional[bytes] = None
        if json_body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(json_body, separators=(",", ":")).encode("utf-8")

        url = f"{self.base_url}{request_uri}"
        try:
            resp = self._session.request(
                method=method.upper(),
                url=url,
                headers=headers,
                data=data,
                timeout=self.timeout,
                stream=stream,
            )
        except requests.RequestException as exc:
            raise ImgserveError(f"Transport error on {method.upper()} {request_uri}: {exc}") from exc

        if resp.status_code == 410:
            body_text = resp.text
            resp.close()
            raise StaleSessionError(body_text or "Resource is stale (410)")

        if allow_304 and resp.status_code == 304:
            return resp

        if not (200 <= resp.status_code < 300):
            body_text = ""
            try:
                body_text = resp.text
            finally:
                resp.close()

            err_code = "http_error"
            err_msg = body_text.strip() or f"Unexpected status {resp.status_code}"
            try:
                parsed = json.loads(body_text)
                if isinstance(parsed, dict):
                    err_code = str(parsed.get("error", err_code))
                    err_msg = str(parsed.get("message", err_msg))
            except ValueError:
                pass
            raise ApiHttpError(resp.status_code, err_code, err_msg, raw_body=body_text)

        return resp

    def _request_json(
        self,
        method: str,
        path_and_query: str,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        resp = self._request(method, path_and_query, json_body=json_body, stream=False)
        try:
            return resp.json()
        except ValueError as exc:
            raise ImgserveError(f"Invalid JSON response from {request_uri_safe(path_and_query)}: {exc}") from exc
        finally:
            resp.close()

    # --- Endpoints ---

    def health(self) -> Dict[str, Any]:
        return self._request_json("GET", "/v1/health")

    def list_scopes(self) -> Tuple[bool, int, List[ScopeInfo]]:
        data = self._request_json("GET", "/v1/scopes")
        scanning = bool(data.get("scanning", False))
        page_size = int(data.get("page_size", 1000))
        scopes = [
            ScopeInfo(
                name=str(item["name"]),
                count=int(item["count"]),
                pages=int(item["pages"]),
                generation=int(item["generation"]),
                scanned_at=str(item.get("scanned_at", "")),
            )
            for item in data.get("scopes", [])
        ]
        return scanning, page_size, scopes

    def create_session(
        self,
        scope: str,
        *,
        start_page: Optional[int] = None,
        page_count: Optional[int] = None,
    ) -> SessionInfo:
        payload: Dict[str, Any] = {}
        if start_page is not None:
            if start_page < 0:
                raise ValueError("start_page must be >= 0")
            payload["start_page"] = start_page
        if page_count is not None:
            if page_count < 1:
                raise ValueError("page_count must be >= 1")
            payload["page_count"] = page_count

        encoded_scope = quote(scope, safe="")
        data = self._request_json("POST", f"/v1/scopes/{encoded_scope}/sessions", json_body=payload)
        return SessionInfo(
            session_id=str(data["session_id"]),
            scope=str(data["scope"]),
            generation=int(data["generation"]),
            total=int(data["total"]),
            start_page=int(data.get("start_page", 0)),
            page_count=int(data.get("page_count", 0)),
            page_size=int(data.get("page_size", 1000)),
            created_at=str(data.get("created_at", "")),
            cursor=0,
            stale=False,
        )

    def get_session(self, session_id: str) -> SessionInfo:
        data = self._request_json("GET", f"/v1/sessions/{session_id}")
        return SessionInfo(
            session_id=str(data["session_id"]),
            scope=str(data["scope"]),
            generation=int(data["generation"]),
            total=int(data["total"]),
            start_page=0,
            page_count=0,
            page_size=1000,
            created_at=str(data.get("created_at", "")),
            cursor=int(data.get("cursor", 0)),
            stale=bool(data.get("stale", False)),
        )

    def get_items(self, session_id: str, *, offset: int = 0, limit: int = 100) -> Tuple[int, List[SessionItem]]:
        if offset < 0:
            raise ValueError("offset must be >= 0")
        if not (1 <= limit <= 500):
            raise ValueError("limit must be between 1 and 500")
        query = urlencode({"offset": offset, "limit": limit})
        data = self._request_json("GET", f"/v1/sessions/{session_id}/items?{query}")
        total = int(data["total"])
        items = [
            SessionItem(
                pos=int(entry["pos"]),
                item_id=int(entry["id"]),
                url=str(entry["url"]),
            )
            for entry in data.get("items", [])
        ]
        return total, items

    def update_cursor(self, session_id: str, cursor: int) -> None:
        if cursor < 0:
            raise ValueError("cursor must be >= 0")
        resp = self._request("PUT", f"/v1/sessions/{session_id}/cursor", json_body={"cursor": cursor})
        resp.close()

    def delete_session(self, session_id: str) -> None:
        resp = self._request("DELETE", f"/v1/sessions/{session_id}")
        resp.close()

    def get_image(
        self,
        image_url_or_path: str,
        *,
        etag: Optional[str] = None,
        byte_range: Optional[str] = None,
    ) -> ImagePayload:
        extra: Dict[str, str] = {}
        if etag:
            extra["If-None-Match"] = etag
        if byte_range:
            extra["Range"] = byte_range

        resp = self._request(
            "GET",
            image_url_or_path,
            extra_headers=extra or None,
            stream=False,
            allow_304=bool(etag),
        )
        try:
            return ImagePayload(
                content=b"" if resp.status_code == 304 else resp.content,
                content_type=resp.headers.get("Content-Type", "application/octet-stream"),
                etag=resp.headers.get("ETag", ""),
                last_modified=resp.headers.get("Last-Modified", ""),
                status_code=resp.status_code,
            )
        finally:
            resp.close()

    def trigger_rescan(self) -> Dict[str, Any]:
        return self._request_json("POST", "/v1/rescan", json_body={})


def request_uri_safe(path_and_query: str) -> str:
    return path_and_query.split("?", 1)[0]


@dataclass
class SlidingSessionRunner:
    """Manages session creation, sliding-window item prefetching, cursor sync, and 410 resets."""

    client: ImgserveClient
    scope: str
    start_page: Optional[int] = None
    page_count: Optional[int] = None
    window_limit: int = 50
    prefetch_ahead: int = 5
    cursor_sync_every: int = 5
    on_stale_reset: Optional[Callable[[SessionInfo], None]] = None

    session: Optional[SessionInfo] = field(default=None, init=False)
    pos: int = field(default=0, init=False)
    _items_by_pos: Dict[int, SessionItem] = field(default_factory=dict, init=False)
    _prefetch_cache: Dict[int, ImagePayload] = field(default_factory=dict, init=False)

    def start(self, resume_session_id: Optional[str] = None) -> SessionInfo:
        self._items_by_pos.clear()
        self._prefetch_cache.clear()
        if resume_session_id:
            info = self.client.get_session(resume_session_id)
            if info.stale:
                info = self.client.create_session(
                    self.scope,
                    start_page=self.start_page,
                    page_count=self.page_count,
                )
                self.pos = 0
            else:
                self.pos = max(0, min(info.cursor, max(0, info.total - 1)))
            self.session = info
        else:
            self.session = self.client.create_session(
                self.scope,
                start_page=self.start_page,
                page_count=self.page_count,
            )
            self.pos = 0

        if self.session.total > 0:
            self._ensure_window(self.pos)
        return self.session

    def _reset_after_410(self) -> None:
        self._items_by_pos.clear()
        self._prefetch_cache.clear()
        self.session = self.client.create_session(
            self.scope,
            start_page=self.start_page,
            page_count=self.page_count,
        )
        self.pos = 0
        if self.session.total > 0:
            self._ensure_window(0)
        if self.on_stale_reset:
            self.on_stale_reset(self.session)

    def _ensure_window(self, from_pos: int) -> None:
        assert self.session is not None
        if self.session.total <= 0 or from_pos >= self.session.total:
            return
        # Refill when fewer than ~10 items remain ahead or current item isn't loaded yet.
        remaining_ahead = 0
        p = from_pos
        while p < self.session.total and p in self._items_by_pos:
            remaining_ahead += 1
            p += 1

        if from_pos in self._items_by_pos and remaining_ahead >= min(10, self.session.total - from_pos):
            return

        fetch_from = from_pos
        while fetch_from in self._items_by_pos and fetch_from < self.session.total:
            fetch_from += 1
        if fetch_from >= self.session.total:
            return

        limit = min(self.window_limit, max(1, self.session.total - fetch_from))
        total, items = self.client.get_items(self.session.session_id, offset=fetch_from, limit=limit)
        self.session.total = total
        for it in items:
            self._items_by_pos[it.pos] = it

    def _prefetch_images(self, center_pos: int) -> None:
        assert self.session is not None
        for step in range(1, self.prefetch_ahead + 1):
            target = center_pos + step
            if target >= self.session.total:
                break
            if target in self._prefetch_cache:
                continue
            item = self._items_by_pos.get(target)
            if item is None:
                break
            try:
                payload = self.client.get_image(item.url)
                self._prefetch_cache[target] = payload
            except ImgserveError:
                # Prefetch failures are non-fatal; current navigation will retry if needed.
                pass

        # Keep a bounded cache around center_pos
        keep_keys = [k for k in self._prefetch_cache if abs(k - center_pos) <= max(self.prefetch_ahead + 4, 12)]
        self._prefetch_cache = {k: self._prefetch_cache[k] for k in keep_keys}

    def current_item_and_image(self, *, prefetch: bool = True) -> Optional[Tuple[SessionItem, ImagePayload]]:
        if self.session is None or self.session.total <= 0:
            return None

        for attempt in range(2):
            try:
                self._ensure_window(self.pos)
                item = self._items_by_pos.get(self.pos)
                if item is None:
                    return None

                payload = self._prefetch_cache.pop(self.pos, None)
                if payload is None:
                    payload = self.client.get_image(item.url)

                if self.cursor_sync_every > 0 and self.pos % self.cursor_sync_every == 0:
                    try:
                        self.client.update_cursor(self.session.session_id, self.pos)
                    except ImgserveError:
                        pass

                if prefetch:
                    self._prefetch_images(self.pos)
                return item, payload
            except StaleSessionError:
                if attempt == 0:
                    self._reset_after_410()
                    continue
                raise
        return None

    def step(self, delta: int) -> Optional[Tuple[SessionItem, ImagePayload]]:
        if self.session is None or self.session.total <= 0:
            return None
        new_pos = max(0, min(self.session.total - 1, self.pos + delta))
        self.pos = new_pos
        return self.current_item_and_image()


def open_image_in_viewer(image_bytes: bytes) -> bool:
    """Display image via Pillow if installed; returns True if opened."""
    try:
        from PIL import Image  # type: ignore

        img = Image.open(io.BytesIO(image_bytes))
        img.show()
        return True
    except Exception:
        return False


def load_secret(secret_arg: Optional[str], secret_file_arg: Optional[str]) -> str:
    if secret_arg:
        return secret_arg.strip()
    if secret_file_arg:
        return Path(secret_file_arg).read_text(encoding="utf-8").strip()
    env_secret = os.environ.get("IMGSERVE_SECRET", "").strip()
    if env_secret:
        return env_secret
    env_file = os.environ.get("IMGSERVE_SECRET_FILE", "/etc/imgserve/secret").strip()
    if env_file and Path(env_file).is_file():
        return Path(env_file).read_text(encoding="utf-8").strip()
    raise ValueError("Provide --secret, --secret-file, IMGSERVE_SECRET, or a readable secret file")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="imgserve v1 Python client")
    parser.add_argument("--base-url", default=os.environ.get("IMGSERVE_URL", "https://isrv.zenc.dev"))
    parser.add_argument("--secret", default=None, help="64-char hex shared secret")
    parser.add_argument("--secret-file", default=None, help="Path to file containing 64-char hex secret")

    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health")
    sub.add_parser("scopes")

    walk_p = sub.add_parser("walk", help="Create/walk a session and fetch/save/view images")
    walk_p.add_argument("--scope", required=True)
    walk_p.add_argument("--start-page", type=int, default=None)
    walk_p.add_argument("--page-count", type=int, default=None)
    walk_p.add_argument("--resume-session", default=None)
    walk_p.add_argument("--steps", type=int, default=3, help="Number of images to step through")
    walk_p.add_argument("--prefetch", type=int, default=3)
    walk_p.add_argument("--out-dir", default=None, help="Optional directory to save fetched images")
    walk_p.add_argument("--show", action="store_true", help="Open images with Pillow if available")
    walk_p.add_argument("--cleanup-session", action="store_true", help="Delete session when finished")

    rescan_p = sub.add_parser("rescan", help="Trigger a background library rescan")
    rescan_p.add_argument("--yes", action="store_true")

    args = parser.parse_args(argv)

    try:
        secret = load_secret(args.secret, args.secret_file)
        with ImgserveClient(args.base_url, secret) as client:
            if args.cmd == "health":
                print(json.dumps(client.health(), indent=2))
                return 0

            if args.cmd == "scopes":
                scanning, page_size, scopes = client.list_scopes()
                print(
                    json.dumps(
                        {
                            "scanning": scanning,
                            "page_size": page_size,
                            "scopes": [sc.__dict__ for sc in scopes],
                        },
                        indent=2,
                    )
                )
                return 0

            if args.cmd == "rescan":
                if not args.yes:
                    print("Pass --yes to trigger /v1/rescan", file=sys.stderr)
                    return 2
                print(json.dumps(client.trigger_rescan(), indent=2))
                return 0

            if args.cmd == "walk":
                out_path = Path(args.out_dir) if args.out_dir else None
                if out_path:
                    out_path.mkdir(parents=True, exist_ok=True)

                runner = SlidingSessionRunner(
                    client,
                    scope=args.scope,
                    start_page=args.start_page,
                    page_count=args.page_count,
                    prefetch_ahead=max(0, args.prefetch),
                    on_stale_reset=lambda s: print(
                        f"[stale-reset] New session {s.session_id} gen={s.generation} total={s.total}",
                        file=sys.stderr,
                    ),
                )
                sess = runner.start(resume_session_id=args.resume_session)
                print(
                    f"Session {sess.session_id} | scope={sess.scope} | gen={sess.generation} | total={sess.total}"
                )
                if sess.total <= 0:
                    return 0

                for idx in range(max(1, args.steps)):
                    res = runner.current_item_and_image() if idx == 0 else runner.step(1)
                    if res is None:
                        break
                    item, img = res
                    saved_to = ""
                    if out_path:
                        ext = img.content_type.split("/")[-1].split(";")[0] or "bin"
                        if ext == "jpeg":
                            ext = "jpg"
                        file_out = out_path / f"{runner.pos:05d}_{item.item_id}.{ext}"
                        file_out.write_bytes(img.content)
                        saved_to = f" -> {file_out}"

                    viewed = open_image_in_viewer(img.content) if args.show else False
                    print(
                        f"[{runner.pos + 1}/{runner.session.total}] id={item.item_id} "
                        f"type={img.content_type} bytes={len(img.content)}"
                        f"{' (opened)' if viewed else ''}{saved_to}"
                    )

                if args.cleanup_session and runner.session:
                    client.delete_session(runner.session.session_id)
                    print(f"Deleted session {runner.session.session_id}")
                return 0

    except ImgserveError as exc:
        print(f"imgserve error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
