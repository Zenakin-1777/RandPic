"""Failures the user may see. ``str(error)`` is always a complete, readable sentence."""

from __future__ import annotations


class ImgServeError(Exception):
    """Base class for everything that can go wrong while talking to the server."""


class Cancelled(Exception):
    """The caller no longer wants the result. Never shown to the user."""


class AuthRejected(ImgServeError):
    """The connection was closed without an answer, which is how imgserve refuses a request."""

    def __init__(self, clock_skew: float | None = None) -> None:
        self.clock_skew = clock_skew
        super().__init__(self._describe(clock_skew))

    @staticmethod
    def _describe(skew: float | None) -> str:
        if skew is not None and abs(skew) > 60:
            minutes = max(1, round(abs(skew) / 60))
            unit = "minute" if minutes == 1 else "minutes"
            direction = "ahead" if skew > 0 else "behind"
            return (
                f"The server refused the request because this computer's clock is about "
                f"{minutes} {unit} {direction}. Turn on automatic time, then try again."
            )
        if skew is not None:
            return (
                "The server closed the connection. This computer's clock looks right, so check "
                "the secret, and that the proxy doesn't rewrite addresses."
            )
        return (
            "The server closed the connection. This usually means a wrong secret, a clock that "
            "is off by more than a minute, or a proxy that rewrites addresses."
        )


class HostNotFound(ImgServeError):
    def __init__(self, host: str) -> None:
        super().__init__(f"Can't find the server “{host}”. Check the address and your connection.")


class TlsFailure(ImgServeError):
    def __init__(self) -> None:
        super().__init__(
            "The server's security certificate couldn't be verified, so nothing was sent."
        )


class TimedOut(ImgServeError):
    def __init__(self) -> None:
        super().__init__("The server took too long to answer. Try again in a moment.")


class Unreachable(ImgServeError):
    def __init__(self) -> None:
        super().__init__("Can't reach the server. It may be off, or you may be offline.")


# Where the server's own wording doesn't tell the user what to do about it.
_ADVICE = {
    "scope_not_found": "A folder in this playlist is no longer on the server. "
    "Edit the playlist to remove it.",
    "page_out_of_range": "A folder in this playlist has fewer pages than before. "
    "Edit the playlist to choose a new start page.",
    "empty_scope": "A folder in this playlist no longer has the chosen images or videos. "
    "Edit the playlist to remove it.",
    "videos_unsupported": "This playlist has videos, which need imgserve 1.2 on the server.",
    "scan_in_progress": "The server is already scanning the library.",
}


class ApiError(ImgServeError):
    """The server answered with an error status."""

    def __init__(self, status: int, code: str = "", message: str = "") -> None:
        self.status = status
        self.code = code
        super().__init__(
            _ADVICE.get(code) or message or f"The server answered with error {status}."
        )

    @property
    def is_gone(self) -> bool:
        """The library was rescanned, so ids from before no longer apply."""
        return self.status == 410

    @property
    def is_missing(self) -> bool:
        return self.status == 404
