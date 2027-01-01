"""Plain data types shared by all layers. Names follow the client specification, section 2."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field, replace
from typing import Any

MAX_SOURCES = 16


@dataclass(frozen=True)
class Scope:
    """A top-level folder on the server."""

    name: str
    count: int
    pages: int
    generation: int

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Scope:
        return cls(
            str(data["name"]), int(data["count"]), int(data["pages"]), int(data["generation"])
        )


@dataclass(frozen=True)
class Library:
    page_size: int
    scanning: bool
    scopes: tuple[Scope, ...]

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Library:
        scopes = tuple(Scope.from_api(entry) for entry in data.get("scopes") or ())
        return cls(int(data["page_size"]), bool(data.get("scanning")), scopes)

    @property
    def image_count(self) -> int:
        return sum(scope.count for scope in self.scopes)


@dataclass(frozen=True)
class Source:
    """One scope plus a page range. Pages are 0-based here and on the wire, 1-based on screen."""

    scope: str
    start_page: int = 0
    page_count: int | None = None  # None means "to the end"

    def to_api(self) -> dict[str, Any]:
        body: dict[str, Any] = {"scope": self.scope, "start_page": self.start_page}
        if self.page_count is not None:
            body["page_count"] = self.page_count
        return body

    def to_json(self) -> dict[str, Any]:
        body: dict[str, Any] = {"scope": self.scope, "startPage": self.start_page}
        if self.page_count is not None:
            body["pageCount"] = self.page_count
        return body

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Source:
        count = data.get("pageCount")
        return cls(
            str(data["scope"]),
            max(0, int(data.get("startPage", 0))),
            None if count is None else max(1, int(count)),
        )

    def describe(self) -> str:
        first = self.start_page + 1
        if self.page_count is None:
            return self.scope if self.start_page == 0 else f"{self.scope} (from page {first})"
        last = self.start_page + self.page_count
        pages = f"page {first}" if first == last else f"pages {first}\u2013{last}"
        return f"{self.scope} ({pages})"

    def estimate(self, count: int, page_size: int) -> int:
        """How many images this source selects from a scope that holds ``count``."""
        start = self.start_page * page_size
        end = count if self.page_count is None else start + self.page_count * page_size
        return max(0, min(end, count) - start)


@dataclass(frozen=True)
class Playlist:
    """A named, saved set of sources, plus where it was left."""

    name: str
    sources: tuple[Source, ...]
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    session_id: str | None = None
    # Last known progress. Display only: the server's cursor decides where to resume.
    position: int = 0
    total: int = 0

    def to_json(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "sources": [source.to_json() for source in self.sources],
        }
        if self.session_id:
            body |= {
                "sessionId": self.session_id,
                "position": self.position,
                "total": self.total,
            }
        return body

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Playlist:
        sources = tuple(Source.from_json(entry) for entry in data["sources"])
        if not sources:
            raise ValueError("a playlist needs at least one source")
        return cls(
            name=str(data["name"]),
            sources=sources,
            id=str(data["id"]),
            session_id=data.get("sessionId") or None,
            position=max(0, int(data.get("position", 0))),
            total=max(0, int(data.get("total", 0))),
        )

    def describe(self) -> str:
        return ", ".join(source.describe() for source in self.sources)

    def without_session(self) -> Playlist:
        return replace(self, session_id=None, position=0, total=0)


@dataclass(frozen=True)
class SessionInfo:
    session_id: str
    total: int
    cursor: int = 0
    stale: bool = False


@dataclass(frozen=True)
class Item:
    """One entry of a session. ``url`` is relative to the server address."""

    pos: int
    scope: str
    id: int
    url: str

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Item:
        return cls(int(data["pos"]), str(data["scope"]), int(data["id"]), str(data["url"]))

    @property
    def file_stem(self) -> str:
        """A readable, filesystem-safe name. The server never reveals the original one."""
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.scope).strip()
        return f"{safe or 'image'}-{self.id}"


def pages_for(count: int, page_size: int) -> int:
    return max(1, math.ceil(count / page_size))
