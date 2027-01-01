"""One video player: libmpv, wrapped so the rest of the app sees plain values and Qt signals.

libmpv reports from its own thread. Everything it says is passed to the interface thread together
with the number of the file it is about, so late news about a previous video is ignored.
"""

from __future__ import annotations

import contextlib
import locale
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from randpic import APP_NAME
from randpic.core.errors import ImgServeError
from randpic.core.remote_file import RemoteFile
from randpic.video.stream import SCHEME, StreamBridge

log = logging.getLogger(__name__)

VIDEO_OUTPUT = "libmpv"  # tests use "null"
AUDIO_OUTPUT = ""  # empty lets libmpv choose; tests use "null"
MIN_SPEED, MAX_SPEED = 0.25, 4.0

_closing: list[threading.Thread] = []


class VideoError(ImgServeError):
    """A problem on this computer, not with the server."""


class Unplayable(VideoError):
    def __init__(self) -> None:
        super().__init__("The file is damaged or in a format that can't be played.")


class PlayerMissing(VideoError):
    def __init__(self) -> None:
        super().__init__("Videos need libmpv. Install the packages python3-mpv and libmpv2.")


def load_library() -> Any:
    """The python-mpv module. Raises ``PlayerMissing`` if it or libmpv isn't installed."""
    try:
        import mpv
    except (ImportError, OSError, RuntimeError) as error:
        log.warning("libmpv is not available: %s", error)
        raise PlayerMissing from error
    return mpv


@dataclass(frozen=True)
class Track:
    id: int
    kind: str  # "audio" or "sub"
    name: str
    selected: bool


@dataclass(frozen=True)
class Status:
    """What is known about the current video. Times are in seconds."""

    position: float = 0.0
    duration: float = 0.0
    buffered: float = 0.0  # how far playback could go without the server
    paused: bool = False
    ended: bool = False
    waiting: bool = False  # for data
    width: int = 0  # as displayed, before any rotation by the user
    height: int = 0
    tracks: tuple[Track, ...] = ()
    details: dict[str, str] = field(default_factory=dict)

    @property
    def playing(self) -> bool:
        return not self.paused and not self.ended


# libmpv property -> how to turn its value into a change of the status
_OBSERVED: dict[str, Callable[[Any], dict[str, Any]]] = {
    "time-pos": lambda value: {"position": max(0.0, float(value))},
    "duration": lambda value: {"duration": float(value)},
    "demuxer-cache-time": lambda value: {"buffered": float(value)},
    "paused-for-cache": lambda value: {"waiting": bool(value)},
    "eof-reached": lambda value: {"ended": bool(value)},
    "track-list": lambda value: {"tracks": tuple(_tracks(value))},
}


class Player(QObject):
    opened = pyqtSignal()  # the first frame can be drawn
    failed = pyqtSignal(Exception)
    ended = pyqtSignal()
    changed = pyqtSignal()  # ``status`` is different

    _reported = pyqtSignal(int, str, object)  # file number, what, value

    def __init__(self, *, hardware_decoding: bool, parent: QObject | None = None) -> None:
        super().__init__(parent)
        library = load_library()
        locale.setlocale(locale.LC_NUMERIC, "C")  # libmpv refuses to start otherwise
        options = {} if not AUDIO_OUTPUT else {"ao": AUDIO_OUTPUT}
        self.mpv = library.MPV(
            vo=VIDEO_OUTPUT,
            hwdec=_hwdec(hardware_decoding),
            keep_open="yes",
            keep_open_pause="no",
            idle="yes",
            hr_seek="yes",
            video_timing_offset=0,  # frames are drawn as soon as they are handed over
            cache="yes",
            demuxer_max_bytes="128MiB",
            demuxer_max_back_bytes="64MiB",
            stream_buffer_size="1MiB",
            # Volume mixers show these; the server's folder names are nobody else's business.
            force_media_title=APP_NAME,
            audio_client_name=APP_NAME,
            # Play exactly the file we were given and nothing it, or a config file, refers to.
            ytdl=False,
            load_scripts=False,
            access_references=False,
            sub_auto="no",
            audio_file_auto="no",
            cover_art_auto="no",
            osd_level=0,
            screenshot_png_compression=1,
            log_handler=_log,
            loglevel="warn",
            **options,
        )
        self._library = library
        self.status = Status()
        self._number = 0  # libmpv numbers the files it is given in the same way
        self._make_file: Callable[[], RemoteFile] | None = None
        self._file: RemoteFile | None = None
        self._announced = False
        self._bridge = StreamBridge(library, self.mpv.handle, self._find)
        self._reported.connect(self._report)
        self._speaking_of = 0  # libmpv's thread only
        self._last_time = -1.0
        for name in _OBSERVED:
            self.mpv.observe_property(name, self._property_changed)
        self.mpv.register_event_callback(self._event)

    # --- commands ------------------------------------------------------------------------

    def load(self, make_file: Callable[[], RemoteFile], start: float, *, paused: bool) -> None:
        self._number += 1
        self._make_file, self._file = make_file, None
        self._announced = False
        self.status = Status(paused=paused)
        self.set("start", f"{start:.2f}" if start else "none")
        self.set("pause", paused)
        self.set("ab-loop-a", "no")
        self.set("ab-loop-b", "no")
        self.set("video-rotate", 0)
        self.set("aid", "auto")
        self.set("sid", "auto")
        self._send("loadfile", f"{SCHEME}://{self._number}", "replace")

    def stop(self) -> None:
        self._make_file = None
        self._announced = True  # nothing more to say about this file
        self._send("stop")
        self.status = Status()

    def set_paused(self, paused: bool) -> None:
        if not paused and self.status.ended:
            self.seek(0)
        self.set("pause", paused)
        self._update(paused=paused)

    def seek(self, seconds: float, *, exact: bool = True) -> None:
        """Go to a time. Inexact is faster, for following a dragged slider."""
        latest = max(0.0, self.status.duration - 0.05)
        seconds = min(max(seconds, 0.0), latest)
        self._send("seek", f"{seconds:.3f}", "absolute+exact" if exact else "absolute+keyframes")
        self._update(position=seconds, ended=False)

    def step(self, direction: int) -> None:
        """Show the next or previous frame, and stay paused."""
        self._send("frame-step" if direction > 0 else "frame-back-step")
        self._update(paused=True, ended=False)

    def set_speed(self, speed: float) -> None:
        self.set("speed", speed)

    def set_sound(self, volume: int, muted: bool) -> None:
        self.set("volume", volume)
        self.set("mute", muted)

    def set_repeat(self, repeat: bool) -> None:
        self.set("loop-file", "inf" if repeat else "no")

    def set_hardware_decoding(self, on: bool) -> None:
        self.set("hwdec", _hwdec(on))

    def mark_part(self) -> str:
        """Set the start of a repeated part, then its end, then stop repeating it."""
        self.mpv.command("ab-loop")
        if self.mpv["ab-loop-b"] != "no":
            return "both"
        return "start" if self.mpv["ab-loop-a"] != "no" else "none"

    def next_track(self, kind: str) -> None:
        self._send("cycle", kind)

    def save_frame(self, path: str) -> None:
        """Write the frame on screen, in full size and without anything drawn over it."""
        try:
            self.mpv.command("screenshot-to-file", path, "video")
        except Exception as error:
            raise VideoError("There is no frame to copy yet.") from error

    @property
    def file_size(self) -> int:
        return self._file.size if self._file else 0

    def close(self) -> None:
        """Stop for good. The render context must already be gone.

        libmpv waits for its threads, which may be waiting for the server, so that happens in the
        background.
        """
        self.blockSignals(True)
        self._make_file = None
        self._send("stop")
        thread = threading.Thread(target=self.mpv.terminate, name="mpv-close", daemon=True)
        thread.bridge = self._bridge  # type: ignore[attr-defined]  # needed until it finishes
        _closing[:] = [other for other in _closing if other.is_alive()] + [thread]
        thread.start()

    def set(self, name: str, value: Any) -> None:
        """Change one of libmpv's properties."""
        text = {True: "yes", False: "no"}[value] if isinstance(value, bool) else str(value)
        self._send("set", name, text)

    def _send(self, *command: str) -> None:
        """Queue a command, without waiting for it or for its result.

        Waiting could stall the interface: libmpv may itself be waiting for a frame to be drawn,
        which is up to this thread. Commands that make no sense just now simply do nothing.
        """
        with contextlib.suppress(Exception):
            self.mpv.command_async(*command)

    # --- on libmpv's threads -------------------------------------------------------------

    def _find(self, number: int) -> RemoteFile | None:
        make = self._make_file
        if number != self._number or make is None:
            return None
        self._file = file = make()
        return file

    def _event(self, event: Any) -> None:
        kinds, kind = self._library.MpvEventID, event.event_id.value
        if kind == kinds.START_FILE:
            self._speaking_of = event.data.playlist_entry_id
            self._last_time = -1.0
        elif kind == kinds.PLAYBACK_RESTART:
            self._reported.emit(self._speaking_of, "frame", self._describe())
        elif kind == kinds.END_FILE and event.data.reason == self._library.MpvEventEndFile.ERROR:
            self._reported.emit(event.data.playlist_entry_id, "error", None)

    def _property_changed(self, name: str, value: Any) -> None:
        if value is None:
            return
        if name == "time-pos":
            if abs(value - self._last_time) < 0.015:
                return
            self._last_time = value
        self._reported.emit(self._speaking_of, name, value)

    def _describe(self) -> dict[str, Any]:
        wanted = ("dwidth", "dheight", "video-format", "audio-codec-name", "container-fps",
                  "hwdec-current", "duration")  # fmt: skip
        found = {}
        for name in wanted:
            with contextlib.suppress(Exception):
                found[name] = getattr(self.mpv, name.replace("-", "_"))
        return found

    # --- on the interface thread ---------------------------------------------------------

    def _report(self, number: int, what: str, value: Any) -> None:
        if number != self._number or self._make_file is None:
            return
        if what == "error":
            self._fail()
        elif what == "frame":
            self._first_frame(value)
        else:
            change = _OBSERVED[what](value)
            finished = change.get("ended") and not self.status.ended
            if finished and self._file and self._file.error:
                self._fail()  # it stopped early because the server did
                return
            self._update(**change)
            if finished:
                self.ended.emit()

    def _first_frame(self, found: dict[str, Any]) -> None:
        if self._announced:
            return
        self._announced = True
        rate = found.get("container-fps")
        codecs = [found.get("video-format"), found.get("audio-codec-name")]
        decoder = found.get("hwdec-current")
        details = {
            "Format": ", ".join(str(codec) for codec in codecs if codec),
            "Rate": f"{rate:.4g} fps" if rate else "",
            "Decoded by": f"graphics card ({decoder})" if decoder not in (None, "", "no") else
            "processor",
        }  # fmt: skip
        self._update(
            # Sound without a picture gets a black one.
            width=int(found.get("dwidth") or 1280),
            height=int(found.get("dheight") or 720),
            duration=float(found.get("duration") or self.status.duration),
            details=details,
        )
        self.opened.emit()

    def _fail(self) -> None:
        reason = (self._file.error if self._file else None) or Unplayable()
        self._announced = True
        self.failed.emit(reason)

    def _update(self, **changes: Any) -> None:
        self.status = replace(self.status, **changes)
        self.changed.emit()


def wait_until_closed(seconds: float) -> bool:
    """Give players that are shutting down some time. False if one needs longer."""
    deadline = time.monotonic() + seconds
    for thread in _closing:
        thread.join(max(0.0, deadline - time.monotonic()))
    return not any(thread.is_alive() for thread in _closing)


def _tracks(entries: Any) -> list[Track]:
    tracks = []
    for entry in entries or ():
        if entry.get("type") in ("audio", "sub"):
            name = entry.get("title") or entry.get("lang") or f"Track {entry['id']}"
            tracks.append(
                Track(int(entry["id"]), entry["type"], str(name), bool(entry.get("selected")))
            )
    return tracks


def _hwdec(on: bool) -> str:
    return "auto-safe" if on else "no"


def _log(level: str, prefix: str, text: str) -> None:
    log.debug("mpv %s %s: %s", level, prefix, text.strip())
