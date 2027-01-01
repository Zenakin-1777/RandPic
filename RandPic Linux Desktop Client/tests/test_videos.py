"""Videos in the whole app, played by the real libmpv without drawing or sound."""

from __future__ import annotations

import pytest
from conftest import DATA, Key, play, press, showing, wait
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QGuiApplication, QImage, QWheelEvent
from PyQt6.QtTest import QTest

from randpic.core import engine
from randpic.core.models import Media, Source

CLIPS = Source("Clips", media=Media.VIDEO)
LANDSCAPE_VIDEOS = Source("Landscapes", media=Media.VIDEO)
LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def go_to(show, wanted):
    """Move to the first item ``wanted`` accepts."""
    for position in range(show._engine.total):
        wait(lambda at=position: show._engine.item(at))
        if wanted(show._engine.item(position)):
            show._seek(position)
            wait(lambda: all(show._settled))
            return
    raise AssertionError("no such item")


@pytest.fixture
def long_video(videos, launch):
    """A slideshow that is playing the 8-second video. Other settings may be given."""

    def start(**settings):
        show = play_any(launch(sources=(CLIPS,), **settings))
        go_to(show, lambda item: item.id == 1)
        return show

    return start


def play_any(window):
    window._play("p1", False)
    wait(lambda: window._slideshow._settled and all(window._slideshow._settled))
    return window._slideshow


def status(show, index=0):
    return show._deck.status(index)


def test_playing_pausing_and_moving_on(videos, launch):
    show = play(launch(sources=(Source("Käse & co"), LANDSCAPE_VIDEOS)))
    go_to(show, lambda item: item.is_video)
    assert (status(show).width, status(show).height) == (320, 180)
    assert show._bottom.video.isVisibleTo(show._bottom)
    wait(lambda: status(show).position > 0.2)

    place = show._engine.position
    press(show, Key.Key_Space)  # pauses instead of going on
    assert not status(show).playing and show._engine.position == place
    press(show, Key.Key_K)
    assert status(show).playing

    go_to(show, lambda item: not item.is_video)
    assert not show._bottom.video.isVisibleTo(show._bottom)
    assert not show._actions["play_pause"].isEnabled()
    place = show._engine.position
    press(show, Key.Key_Space)
    assert show._engine.position == place + 1


def test_clicks_on_a_video(long_video):
    show = long_video()
    middle = QPoint(500, 300)
    place = show._engine.position
    QTest.mouseClick(show.canvas, LEFT, pos=middle)
    assert not status(show).playing
    asked = []
    show.fullscreen_requested.connect(asked.append)
    QTest.mouseDClick(show.canvas, LEFT, pos=middle)
    assert asked == [True]
    assert not status(show).playing  # the two clicks cancelled out
    assert show._engine.position == place

    show._set("video_click", "none")
    QTest.mouseClick(show.canvas, LEFT, pos=middle)
    assert not status(show).playing and show._engine.position == place
    show._set("video_click", "navigate")
    QTest.mouseClick(show.canvas, LEFT, pos=QPoint(10 if place else 900, 300))
    assert show._engine.position != place


def test_clicks_and_wheel_can_be_ignored(launch):
    show = play(launch(click="none", wheel="none"))
    QTest.mouseClick(show.canvas, LEFT, pos=QPoint(900, 300))
    roll(show, -120)
    assert show._engine.position == 0
    press(show, Key.Key_Right)
    assert show._engine.position == 1


def roll(show, delta):
    at = QPointF(500, 300)
    event = QWheelEvent(
        at, at, QPoint(), QPoint(0, delta), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    show.canvas.wheelEvent(event)


def test_the_wheel_can_change_the_volume(long_video):
    show = long_video(video_wheel="volume", video_volume=50, video_muted=False)
    place = show._engine.position
    roll(show, 120)
    assert show._deck.volume == 55 and show._engine.position == place


def test_sound_starts_off_and_the_volume_is_remembered(long_video):
    show = long_video(video_volume=60)
    player = show._deck.player(0)
    wait(lambda: player.mpv.mute and player.mpv.volume == 60)
    press(show, Key.Key_M)
    wait(lambda: not player.mpv.mute)
    press(show, Key.Key_Up)
    wait(lambda: player.mpv.volume == 65)
    services = show._services
    press(show, Key.Key_Q)
    assert services.settings.video_volume == 65
    assert services.settings.video_muted  # the next playlist starts silent again


def test_seeking_speed_and_frames(long_video):
    show = long_video(video_skip_seconds=3)
    press(show, Key.Key_K)
    press(show, Key.Key_Right, SHIFT)
    wait(lambda: 2.9 < status(show).position < 4)
    press(show, Key.Key_Left, SHIFT)
    show._bottom.video.time.chosen.emit(0.5)
    wait(lambda: abs(status(show).position - 4) < 0.1 and not show._deck.player(0).mpv.seeking)
    QTest.qWait(200)
    before = status(show).position
    press(show, Key.Key_Period)
    wait(lambda: 0 < status(show).position - before < 0.1)
    show._change_speed(1)
    wait(lambda: show._deck.player(0).mpv.speed == 1.25)
    press(show, Key.Key_Backspace)
    wait(lambda: show._deck.player(0).mpv.speed == 1.0)


@pytest.mark.parametrize("choice", ["loop", "stop", "next"])
def test_what_happens_at_the_end(long_video, choice):
    show = long_video(video_end=choice)
    place, session = show._engine.position, show._engine.session_id
    show._deck.player(0).seek(7.5)
    if choice == "loop":
        wait(lambda: status(show).position > 7)
        wait(lambda: 0 < status(show).position < 3)
        assert show._engine.position == place
    elif choice == "stop":
        wait(lambda: status(show).ended)
        assert show._engine.position == place
        press(show, Key.Key_K)  # plays it again
        wait(lambda: 0.1 < status(show).position < 2)
    else:
        # The last one is followed by a new shuffle.
        wait(lambda: show._engine.position != place or show._engine.session_id != session)


def test_autoplay_waits_for_the_end(long_video):
    show = long_video(interval_seconds=1)
    place, session = show._engine.position, show._engine.session_id
    press(show, Key.Key_P)
    QTest.qWait(1500)
    assert (show._engine.position, show._engine.session_id) == (place, session)
    press(show, Key.Key_K)
    show._deck.player(0).seek(7.6)
    QTest.qWait(700)
    assert (show._engine.position, show._engine.session_id) == (place, session)  # paused
    press(show, Key.Key_K)
    wait(lambda: (show._engine.position, show._engine.session_id) != (place, session))


def test_autoplay_can_move_on_during_a_video(long_video):
    show = long_video(interval_seconds=1, video_autoplay="interval")
    place, session = show._engine.position, show._engine.session_id
    press(show, Key.Key_P)
    wait(lambda: (show._engine.position, show._engine.session_id) != (place, session), 3)


def test_going_back_continues_where_it_was(long_video):
    show = long_video()
    place = show._engine.position
    show._deck.player(0).seek(4)
    wait(lambda: status(show).position >= 4)
    show._seek(1 - place)
    wait(lambda: all(show._settled))
    show._seek(place)
    wait(lambda: showing(show))
    wait(lambda: status(show).position >= 4)


def test_a_broken_video_does_not_stop_the_show(videos, launch, server):
    show = play_any(launch(sources=(CLIPS,)))
    go_to(show, lambda item: item.id == 0)
    assert "couldn't be played" in show.canvas.cells[0].message
    server.library.files("Clips", "video")[0].write_bytes((DATA / "short.mp4").read_bytes())
    show._library.forget()  # it was loaded ahead while broken
    press(show, Key.Key_K)
    wait(lambda: showing(show))
    assert status(show).width == 320


def test_a_rescan_while_a_video_is_next(videos, launch, server):
    show = play_any(launch(sources=(LANDSCAPE_VIDEOS,), video_prefetch=0))
    old = show._engine.session_id
    server.library.rescan()
    press(show, Key.Key_Right)
    wait(lambda: show._engine.session_id != old and showing(show))
    assert show._pill.text() == engine.NOTICE_LIBRARY_UPDATED


def test_upcoming_videos_are_started_ahead(videos, launch, server):
    show = play(launch(sources=(LANDSCAPE_VIDEOS,)))
    wait(lambda: show._library.ready(show._engine.item(1).url))
    asked = len(server.library.log)
    press(show, Key.Key_Right)
    wait(lambda: showing(show))
    assert not [path for _, path in server.library.log[asked:] if "/videos/" in path]


def test_side_by_side_only_one_is_heard(videos, launch):
    show = play(launch(sources=(LANDSCAPE_VIDEOS,), columns=2, video_muted=False))
    first, second = show._deck.player(0), show._deck.player(1)
    wait(lambda: (first.mpv.mute, second.mpv.mute) == (False, True))
    QTest.mouseMove(show.canvas, QPoint(900, 300))
    wait(lambda: (first.mpv.mute, second.mpv.mute) == (True, False))
    press(show, Key.Key_1, CTRL)
    wait(lambda: showing(show))
    assert show._deck.player(1) is None


def test_zooming_and_turning_a_video(long_video):
    show = long_video()
    pane = show._deck._places[0].pane
    show.canvas.zoom_by(2)
    _, size, scale, _, _ = pane.view
    assert size.width() == 180 and scale == pytest.approx(700 / 320 * 2)
    press(show, Key.Key_R)
    _, size, scale, _, turn = pane.view
    assert size.width() == 320 and turn == 90 and scale == pytest.approx(1000 / 320)


def test_saving_the_video_a_frame_and_copying(long_video, home):
    show = long_video()
    show._save()
    wait(lambda: "Saved to" in show._pill.text())
    out = home / "out"
    assert (out / "Clips-1.webm").read_bytes() == (DATA / "long.webm").read_bytes()
    show._save()
    wait(lambda: "Already saved" in show._pill.text())
    press(show, Key.Key_K)
    show._save_frame()
    frames = list(out.glob("Clips-1 at 0-0*.png"))
    assert len(frames) == 1 and QImage(str(frames[0])).width() == 180
    show._copy()
    assert QGuiApplication.clipboard().image().height() == 320


def test_the_shield_stops_everything_but_its_own_key(long_video):
    show = long_video()
    place = show._engine.position
    press(show, Key.Key_K, CTRL)
    shield = show._shield
    assert shield.isVisibleTo(show)
    for key in (Key.Key_Right, Key.Key_K, Key.Key_Escape, Key.Key_Q):
        press(shield, key)
    QTest.mouseClick(shield, LEFT)
    assert show._engine.position == place and status(show).playing
    press(shield, Key.Key_K, CTRL)
    assert not shield.isVisibleTo(show)
    press(show, Key.Key_K)
    assert not status(show).playing


def test_esc_twice(launch):
    window = launch(esc_twice=True)
    show = play(window)
    press(show, Key.Key_Escape)
    assert window._slideshow is show and "again" in show._pill.text()
    press(show, Key.Key_Escape)
    assert window._slideshow is None


def test_videos_stop_while_minimised(long_video):
    show = long_video()
    show.window_state_changed(False, True)
    assert not status(show).playing
    show.window_state_changed(False, False)
    assert status(show).playing


def test_choosing_videos_in_the_editor(videos, launch):
    window = launch()
    window._edit("p1")
    editor = window._editor
    wait(lambda: editor._folders)
    folders = {folder.scope.name: folder for folder in editor._folders.rows()}
    assert set(folders["Clips"].choices) == {Media.VIDEO}
    assert set(folders["Käse & co"].choices) == {Media.IMAGE}
    folders["Clips"].choices[Media.VIDEO].check.click()
    folders["Landscapes"].choices[Media.IMAGE].check.click()
    folders["Landscapes"].choices[Media.VIDEO].check.click()
    assert editor._summary.text() == "3 folders, about 30 images and 4 videos"
    editor._save.click()
    saved = window._services.store.playlist("p1")
    assert set(saved.sources) == {Source("Käse & co"), CLIPS, LANDSCAPE_VIDEOS}


def test_editing_with_a_server_without_videos(videos, launch, server):
    server.library.video_support = False
    window = launch(sources=(Source("Landscapes"), CLIPS))
    window._edit("p1")
    editor = window._editor
    wait(lambda: editor._folders)
    assert len(editor._missing) == 1
    assert not editor._save.isEnabled()
    editor._remove_missing(editor._missing[0])
    assert editor._save.isEnabled()
    assert editor._selection.sources() == (Source("Landscapes"),)
