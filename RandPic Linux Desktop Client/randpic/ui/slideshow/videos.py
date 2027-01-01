"""The videos in view: one player per place on screen, and the sound and speed they share."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PyQt6.QtCore import QObject, QSizeF, pyqtSignal
from PyQt6.QtWidgets import QWidget

from randpic.core.errors import ImgServeError
from randpic.core.models import Item
from randpic.storage.settings import Settings
from randpic.video.library import VideoLibrary
from randpic.video.pane import VideoPane
from randpic.video.player import MAX_SPEED, MIN_SPEED, Player, Status

log = logging.getLogger(__name__)

_SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0)
_WORTH_RESUMING = 3.0  # seconds from either end


@dataclass
class _Place:
    pane: VideoPane
    item: Item | None = None
    opened: bool = False


class VideoDeck(QObject):
    ready = pyqtSignal(int, object, QSizeF)  # place, its pane, size of the video
    failed = pyqtSignal(int, Exception)
    ended = pyqtSignal(int)
    changed = pyqtSignal(int)  # position, pause, buffering, …

    def __init__(self, library: VideoLibrary, surface: QWidget, settings: Settings) -> None:
        super().__init__(surface)
        self._library = library
        self._surface = surface
        self._places: dict[int, _Place] = {}
        self._positions: dict[str, float] = {}  # where each video was left, by address
        self._audible = 0
        self._resume_later: list[Player] = []
        self.volume = settings.video_volume
        self.muted = settings.video_muted
        self.speed = 1.0
        self.repeating = True
        self.always_start = False  # auto-play would otherwise wait for ever
        self._start = settings.video_start
        self._hardware = settings.video_hardware

    def apply(self, settings: Settings) -> None:
        self._start = settings.video_start
        if settings.video_hardware != self._hardware:
            self._hardware = settings.video_hardware
            for place in self._places.values():
                place.pane.player.set_hardware_decoding(self._hardware)

    # --- what is shown -------------------------------------------------------------------

    def load(self, index: int, item: Item) -> None:
        """Get ``item`` ready in place ``index``. ``ready`` or ``failed`` follows."""
        place = self._places.get(index)
        if place is None:
            try:
                place = self._places[index] = self._make_place(index)
            except ImgServeError as error:
                self.failed.emit(index, error)
                return
        elif place.item == item:
            return
        place.item, place.opened = item, False
        player = place.pane.player
        player.set_speed(self.speed)
        player.set_repeat(self.repeating)
        self._apply_sound()
        start = self._positions.get(item.url, 0.0)
        player.load(
            self._library.source(item.url), start, paused=not (self._start or self.always_start)
        )

    def release(self) -> None:
        """Stop everything, remembering where."""
        for place in self._places.values():
            self._remember(place)
            place.pane.player.stop()
            place.item, place.opened = None, False
        self._resume_later.clear()

    def reload(self, index: int) -> bool:
        """Try a video that failed again."""
        place = self._places.get(index)
        if place is None or place.item is None:
            return False
        item, place.item = place.item, None
        self.load(index, item)
        return True

    def limit_places(self, count: int) -> None:
        for index in [index for index in self._places if index >= count]:
            place = self._places.pop(index)
            self._remember(place)
            self._discard(place)

    def close(self) -> None:
        self.limit_places(0)

    def player(self, index: int) -> Player | None:
        """The player in place ``index``, if it shows a video."""
        place = self._places.get(index)
        return place.pane.player if place and place.opened else None

    def status(self, index: int) -> Status | None:
        player = self.player(index)
        return player.status if player else None

    @property
    def shown(self) -> list[Status]:
        return [place.pane.player.status for place in self._places.values() if place.opened]

    # --- shared by all -------------------------------------------------------------------

    def set_audible(self, index: int) -> None:
        """Only one place is heard."""
        if index != self._audible:
            self._audible = index
            self._apply_sound()

    def set_volume(self, volume: int) -> None:
        self.volume = min(max(volume, 0), 100)
        self.muted = self.volume == 0
        self._apply_sound()

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if not muted and self.volume == 0:
            self.volume = 30
        self._apply_sound()

    def change_speed(self, step: int) -> None:
        nearest = min(range(len(_SPEEDS)), key=lambda i: abs(_SPEEDS[i] - self.speed))
        self.set_speed(_SPEEDS[min(max(nearest + step, 0), len(_SPEEDS) - 1)])

    def set_speed(self, speed: float) -> None:
        self.speed = min(max(speed, MIN_SPEED), MAX_SPEED)
        for place in self._places.values():
            place.pane.player.set_speed(self.speed)

    def set_repeating(self, repeating: bool) -> None:
        self.repeating = repeating
        for place in self._places.values():
            place.pane.player.set_repeat(repeating)

    def set_suspended(self, suspended: bool) -> None:
        """Pause while nobody can see the window, and carry on afterwards."""
        if suspended:
            for place in self._places.values():
                player = place.pane.player
                if place.item and player.status.playing:
                    player.set_paused(True)
                    self._resume_later.append(player)
        else:
            players, self._resume_later = self._resume_later, []
            for player in players:
                player.set_paused(False)

    # --- internals -----------------------------------------------------------------------

    def _make_place(self, index: int) -> _Place:
        pane = VideoPane(self._surface, hardware_decoding=self._hardware)
        place = _Place(pane)
        player = pane.player
        player.opened.connect(lambda: self._opened(index, place))
        player.failed.connect(lambda error: self._failed(index, place, error))
        player.ended.connect(lambda: self.ended.emit(index))
        player.changed.connect(lambda: self.changed.emit(index))
        return place

    def _opened(self, index: int, place: _Place) -> None:
        place.opened = True
        status = place.pane.player.status
        self.ready.emit(index, place.pane, QSizeF(status.width, status.height))

    def _failed(self, index: int, place: _Place, error: Exception) -> None:
        self._remember(place)
        place.opened = False
        self.failed.emit(index, error)

    def _remember(self, place: _Place) -> None:
        if place.item is None or not place.opened:
            return
        status, url = place.pane.player.status, place.item.url
        if _WORTH_RESUMING < status.position < status.duration - _WORTH_RESUMING:
            self._positions[url] = status.position
        else:
            self._positions.pop(url, None)

    def _apply_sound(self) -> None:
        for index, place in self._places.items():
            place.pane.player.set_sound(self.volume, self.muted or index != self._audible)

    @staticmethod
    def _discard(place: _Place) -> None:
        place.pane.hide()
        place.pane.close_player()
        place.pane.deleteLater()
