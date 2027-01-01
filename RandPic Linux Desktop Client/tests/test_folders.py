"""Choosing folders at any depth."""

from __future__ import annotations

import pytest
from conftest import Key, play, press, wait
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from randpic.core.models import Item, Library, Media, Playlist, Source
from randpic.core.selection import Selection
from randpic.ui.editor_page import FolderList

IMAGE, VIDEO = Media.IMAGE, Media.VIDEO


def library(*names, videos=0):
    pool = {"count": 10, "pages": 1}
    return Library.from_api({
        "page_size": 10,
        "scopes": [{"name": n, **pool, "videos": {"count": videos, "pages": 1}} for n in names],
    })  # fmt: skip


def test_folders_form_a_tree():
    lib = library("b", "a", "a/x", "a/x/1", "a/Y", "a b", "b/lost/deep")
    assert [s.name for s in lib.folders_in()] == ["a", "a b", "b"]
    assert [s.title for s in lib.folders_in("a")] == ["x", "Y"]
    assert [s.name for s in lib.folders_in("a/x")] == ["a/x/1"]
    # Its parent isn't listed, so it shows up in the nearest folder that is.
    assert [s.name for s in lib.folders_in("b")] == ["b/lost/deep"]
    assert lib.total(IMAGE) == 30  # not counted again further down


def test_a_whole_folder_covers_what_is_inside():
    inner, outer = Source("a/x/1"), Source("a")
    selection = Selection([inner, Source("a/x", media=VIDEO), Source("ab")])
    assert selection.chosen_inside("a") == 2
    selection.put(outer)
    assert selection.covered_by("a/x/1", IMAGE) == "a"
    assert selection.covered_by("a/x", VIDEO) is None
    assert selection.covered_by("ab", IMAGE) is None
    assert selection.sources() == (outer, Source("a/x", media=VIDEO), Source("ab"))
    selection.put(Source("a", 0, 2))  # only some pages: what is inside is needed again
    assert inner in selection.sources()
    selection.remove("a", IMAGE)
    assert selection.sources()[1] == inner


def test_descriptions_show_paths():
    playlist = Playlist("P", (Source("a/x"), Source("a/x", media=VIDEO), Source("b/y", 1)))
    assert playlist.describe() == "a / x (images and videos), b / y (from page 2)"


def test_items_know_their_folder():
    data = {"pos": 0, "scope": "a", "id": 3, "url": "/v1/images/a/1/3", "folder": "a/x"}
    assert Item.from_api(data).folder == "a/x"
    assert Item.from_api(data).file_stem == "a-3"
    del data["folder"]  # imgserve before 1.3
    assert Item.from_api(data).folder == "a"


@pytest.fixture
def nested(videos, server):
    trips = videos / "Landscapes" / "nested" / "Alps & sea" / "Day 1"
    trips.mkdir(parents=True)
    source = videos / "Landscapes"
    (trips / "one.png").write_bytes((source / "nested" / "0000.png").read_bytes())
    (trips / "clip.mp4").write_bytes((source / "a.mp4").read_bytes())
    server.library.rescan()
    return "Landscapes/nested/Alps & sea/Day 1"


def edit(window):
    window._edit("p1")
    wait(lambda: window._editor._folders)
    return window._editor


def row(editor, name):
    return next(row for row in editor._folders.rows() if row.scope.name == name)


def test_choosing_and_playing_a_nested_folder(nested, launch, server):
    window = launch(sources=(Source("Clips", media=VIDEO),))
    editor = edit(window)
    row(editor, "Clips").choices[VIDEO].check.click()
    for name in ("Landscapes", "Landscapes/nested", "Landscapes/nested/Alps & sea"):
        row(editor, name).expander.click()
    assert row(editor, "Landscapes/nested").scope.title == "nested"
    day = row(editor, nested)
    day.choices[IMAGE].check.click()
    day.choices[VIDEO].check.click()
    assert editor._summary.text() == "1 folder, about 1 image and 1 video"
    editor._save.click()
    assert window._services.store.playlist("p1").sources == (
        Source(nested), Source(nested, media=VIDEO),
    )  # fmt: skip
    show = play(window)
    assert show._engine.total == 2
    assert show._top.folder.text() == "Landscapes / nested / Alps & sea / Day 1"

    press(show, Key.Key_Q)
    editor = edit(window)  # the folders around the choice are open now
    assert row(editor, nested).choices[IMAGE].check.isChecked()


def test_a_ticked_folder_includes_those_inside(nested, launch):
    editor = edit(launch(sources=(Source(nested),)))
    outer, inner = row(editor, "Landscapes"), row(editor, nested)
    outer.choices[IMAGE].check.click()
    check = inner.choices[IMAGE].check
    assert check.isChecked() and not check.isEnabled()
    assert check.toolTip() == "Included in Landscapes"
    assert editor._selection.sources() == (Source("Landscapes"),)
    outer.choices[IMAGE].to_end.setChecked(False)  # one page only, so no longer all of it
    assert check.isEnabled() and check.isChecked()
    outer.choices[IMAGE].check.click()
    assert editor._selection.sources() == (Source(nested),)
    outer.expander.click()
    assert outer._note.text() == "1 ticked inside"


def test_clicking_a_name(nested, launch):
    window = launch()
    editor = edit(window)
    outer, clips = row(editor, "Landscapes"), row(editor, "Clips")
    QTest.mouseClick(outer, Qt.MouseButton.LeftButton, pos=QPoint(150, 15))
    assert outer.inside is not None and not outer.choices[VIDEO].check.isChecked()
    QTest.mouseClick(clips, Qt.MouseButton.LeftButton, pos=QPoint(150, 15))
    assert clips.choices[VIDEO].check.isChecked()


def test_searching_finds_nested_folders(nested, launch, server):
    for number in range(8):
        (server.library.media / "Landscapes" / "more" / f"n{number}").mkdir(parents=True)
        (server.library.media / "Landscapes" / "more" / f"n{number}" / "a.mp4").write_bytes(b"x")
    server.library.rescan()
    editor = edit(launch())
    editor._filter.setText("day")
    editor._apply_filter()
    (found,) = editor._found.rows()
    assert found.scope.name == nested
    found.choices[VIDEO].check.click()
    assert Source(nested, media=VIDEO) in editor._selection.sources()
    editor._filter.setText("nested/alps")
    editor._apply_filter()
    assert [r.scope.title for r in editor._found.rows()] == ["Alps & sea", "Day 1"]
    editor._filter.clear()
    editor._apply_filter()
    assert editor._found is None and not editor._folders.isHidden()


def test_long_lists_are_built_in_parts(qt):
    lib = library("a", *(f"a/{n:04}" for n in range(950)), "a/0700/deep")
    folders = FolderList(lib.folders_in(), lib, Selection())
    (top,) = folders.rows()
    top.expand()
    assert len(list(folders.rows())) == 101
    assert top.inside._more.text() == "Show more (850 left)"
    folders.reveal("a/0700/deep")
    assert len(list(folders.rows())) == 802


@pytest.mark.parametrize(
    ("support", "text"),
    [(False, "Videos need imgserve 1.2"), (True, "found no videos")],
)
def test_the_editor_says_why_there_are_no_videos(launch, server, support, text):
    server.library.video_support = support
    editor = edit(launch())
    assert text in editor._status.text() and not editor._status.isHidden()


def test_a_server_that_lists_only_top_folders(nested, launch, server):
    server.library.nested_scopes = False
    editor = edit(launch(sources=(Source("Landscapes"),)))
    assert not row(editor, "Landscapes")._nested
    assert editor._save.isEnabled()
