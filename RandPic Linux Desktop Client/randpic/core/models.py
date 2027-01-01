"""Plain data types shared by all layers. Names follow the client specification, section 2."""

from __future__ import annotations

import enum
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any


class Media(enum.Enum):
    """The kinds of files the server holds. Values are the names used on the wire."""

    IMAGE = "image"
    VIDEO = "video"

    @classmethod
    def parse(cls, name: Any) -> Media:
        """Servers and playlists from before videos were supported don't name the kind."""
        return cls.VIDEO if name == cls.VIDEO.value else cls.IMAGE

    def count(self, number: int) -> str:
        """For example "1 video" or "1,200 images"."""
        return f"{number:,} {self.value}" + ("" if number == 1 else "s")


@dataclass(frozen=True)
class Pool:
    """All images, or all videos, of one folder. Each is counted and paged on its own."""

    count: int
    pages: int

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Pool:
        return cls(int(data["count"]), int(data["pages"]))


def folder_text(path: str) -> str:
    """How a folder is shown: "Trips/2025" becomes "Trips / 2025"."""
    return path.replace("/", " / ")


def parents_of(path: str) -> Iterator[str]:
    """The folders that ``path`` lies in, nearest first."""
    while "/" in path:
        path = path.rpartition("/")[0]
        yield path


def tree_order(path: str) -> list[str]:
    """Sorts folders by name, each one directly before what is inside it."""
    return path.casefold().split("/")


@dataclass(frozen=True)
class Scope:
    """A folder on the server with everything beneath it, at any depth.

    ``name`` is its path. Servers before imgserve 1.3 only list the top level.

    ``videos`` is None if the server is older than imgserve 1.2 and doesn't know videos.
    """

    name: str
    images: Pool
    videos: Pool | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Scope:
        videos = data.get("videos")
        return cls(
            str(data["name"]), Pool.from_api(data), Pool.from_api(videos) if videos else None
        )

    @property
    def title(self) -> str:
        return self.name.rpartition("/")[2]

    def pool(self, media: Media) -> Pool | None:
        return self.images if media is Media.IMAGE else self.videos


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
    def supports_videos(self) -> bool:
        return any(scope.videos is not None for scope in self.scopes)

    @property
    def max_sources(self) -> int:
        """The server allows 16 folders, and since videos are supported, two sources for each."""
        return 32 if self.supports_videos else 16

    @cached_property
    def _inside(self) -> dict[str, list[Scope]]:
        inside: dict[str, list[Scope]] = {}
        names = {scope.name for scope in self.scopes}
        for scope in sorted(self.scopes, key=lambda s: tree_order(s.name)):
            parent = next((path for path in parents_of(scope.name) if path in names), "")
            inside.setdefault(parent, []).append(scope)
        return inside

    def folders_in(self, name: str = "") -> list[Scope]:
        """The folders directly inside another one, or the top-level ones."""
        return self._inside.get(name, [])

    def total(self, media: Media) -> int:
        # Folders further down are already counted in the ones at the top.
        return sum(pool.count for scope in self.folders_in() if (pool := scope.pool(media)))


@dataclass(frozen=True)
class Source:
    """The images or videos of one scope, and which pages of them.

    Pages are 0-based here and on the wire, 1-based on screen.
    """

    scope: str
    start_page: int = 0
    page_count: int | None = None  # None means "to the end"
    media: Media = Media.IMAGE

    @property
    def whole(self) -> bool:
        return self.start_page == 0 and self.page_count is None

    def to_api(self) -> dict[str, Any]:
        body: dict[str, Any] = {"scope": self.scope, "start_page": self.start_page}
        if self.page_count is not None:
            body["page_count"] = self.page_count
        if self.media is not Media.IMAGE:
            # Only named when needed: servers before 1.2 reject fields they don't know.
            body["media"] = self.media.value
        return body

    def to_json(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "scope": self.scope,
            "media": self.media.value,
            "startPage": self.start_page,
        }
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
            Media.parse(data.get("media")),
        )

    def describe(self) -> str:
        first = self.start_page + 1
        details = ["videos"] if self.media is Media.VIDEO else []
        name = folder_text(self.scope)
        if self.page_count is None:
            details += [f"from page {first}"] if self.start_page else []
        else:
            last = self.start_page + self.page_count
            details.append(f"page {first}" if first == last else f"pages {first}\u2013{last}")
        return f"{name} ({', '.join(details)})" if details else name

    def estimate(self, count: int, page_size: int) -> int:
        """How many files this source selects from a pool that holds ``count``."""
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

    @property
    def has_videos(self) -> bool:
        return any(source.media is Media.VIDEO for source in self.sources)

    def describe(self) -> str:
        parts = []
        for scope in dict.fromkeys(source.scope for source in self.sources):
            sources = [source for source in self.sources if source.scope == scope]
            if len(sources) > 1 and all(source.whole for source in sources):
                parts.append(f"{folder_text(scope)} (images and videos)")
            else:
                parts += [source.describe() for source in sources]
        return ", ".join(parts)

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
    media: Media = Media.IMAGE
    folder: str = ""  # where exactly it lies; ``scope`` is the top-level folder

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Item:
        return cls(
            int(data["pos"]),
            str(data["scope"]),
            int(data["id"]),
            str(data["url"]),
            Media.parse(data.get("media")),
            str(data.get("folder") or data["scope"]),
        )

    @property
    def is_video(self) -> bool:
        return self.media is Media.VIDEO

    @property
    def file_stem(self) -> str:
        """A readable, filesystem-safe name. The server never reveals the original one."""
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.scope).strip()
        return f"{safe or self.media.value}-{self.id}"
