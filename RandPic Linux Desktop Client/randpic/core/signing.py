"""Request signing for imgserve (docs/API.md section 1)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Generator

import httpx

MIN_SECRET_LENGTH = 32


def signature(secret: str, method: str, request_uri: str, timestamp: str, nonce: str) -> str:
    """Return the lowercase hex HMAC-SHA256 the server expects for one request."""
    message = "\n".join((method, request_uri, timestamp, nonce))
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


class SignedAuth(httpx.Auth):
    """Signs every request as it is sent, so each attempt carries a fresh nonce."""

    def __init__(self, secret: str) -> None:
        self._secret = secret

    def __repr__(self) -> str:  # the secret must never reach a log or traceback
        return "SignedAuth(<secret hidden>)"

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(16)
        # raw_path is the exact request target that goes on the wire, query included.
        target = request.url.raw_path.decode("ascii")
        request.headers["X-Img-Timestamp"] = timestamp
        request.headers["X-Img-Nonce"] = nonce
        request.headers["X-Img-Signature"] = signature(
            self._secret, request.method, target, timestamp, nonce
        )
        yield request
