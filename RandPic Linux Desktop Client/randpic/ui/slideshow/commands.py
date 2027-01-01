"""Everything the slideshow can do, in one table.

Shortcuts, the right-click menu, tooltips and the shortcut list are all built from here, so they
cannot disagree with each other.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    id: str
    text: str
    group: str
    keys: tuple[str, ...] = ()
    icon: str = ""
    checkable: bool = False
    repeats: bool = False  # holding the key down repeats it


COMMANDS = (
    Command("next", "Next", "Move", ("Right", "Space"), "next", repeats=True),
    Command("previous", "Previous", "Move", ("Left",), "previous", repeats=True),
    Command("forward_10", "Forward 10", "Move", ("PgDown",), repeats=True),
    Command("back_10", "Back 10", "Move", ("PgUp",), repeats=True),
    Command("first", "First image", "Move", ("Home",)),
    Command("last", "Last image", "Move", ("End",)),
    Command("jump", "Go to number", "Move", ("G",)),
    Command("reshuffle", "Start over, reshuffled", "Move", ("Ctrl+R",), "shuffle"),
    Command("autoplay", "Auto-play", "Auto-play", ("P",), "play", checkable=True),
    Command("slower", "Slower", "Auto-play", ("[",), "minus", repeats=True),
    Command("faster", "Faster", "Auto-play", ("]",), "plus", repeats=True),
    Command("fullscreen", "Fullscreen", "View", ("F", "F11"), "enter_fullscreen", checkable=True),
    Command("next_monitor", "Move to the next monitor", "View", ("M",)),
    Command("columns_1", "One image", "View", ("Ctrl+1",), "one", checkable=True),
    Command("columns_2", "Two side by side", "View", ("Ctrl+2",), "two", checkable=True),
    Command("columns_3", "Three side by side", "View", ("Ctrl+3",), "three", checkable=True),
    Command("fit", "Fit", "View", ("1",), checkable=True),
    Command("fill", "Fill", "View", ("2",), checkable=True),
    Command("actual", "Actual size", "View", ("3",), checkable=True),
    Command("zoom_in", "Zoom in", "View", ("+", "="), repeats=True),
    Command("zoom_out", "Zoom out", "View", ("-",), repeats=True),
    Command("zoom_reset", "Reset zoom", "View", ("0",)),
    Command("rotate_right", "Rotate right", "View", ("R",)),
    Command("rotate_left", "Rotate left", "View", ("Shift+R",)),
    Command("backdrop", "Blurred backdrop", "View", ("B",), checkable=True),
    Command("save", "Save image", "Image", ("Ctrl+S",), "save"),
    Command("save_as", "Save image as…", "Image", ("Ctrl+Shift+S",)),
    Command("copy", "Copy image", "Image", ("Ctrl+C",)),
    Command("open", "Open in image viewer", "Image", ("O",)),
    Command("wallpaper", "Use as wallpaper", "Image"),
    Command("info", "Image details", "Image", ("I",), "info", checkable=True),
    Command("pin", "Keep controls visible", "Window", ("H",), checkable=True),
    Command("help", "Keyboard shortcuts", "Window", ("F1", "?"), "keyboard", checkable=True),
    Command("leave", "Back to playlists", "Window", ("Q",), "back"),
    Command("lock", "Lock", "Window", ("Ctrl+L",), "lock"),
)

# Not commands of their own, but worth listing next to them.
MOUSE_HELP = (
    ("Click", "Next (left side: previous)"),
    ("Wheel", "Next and previous"),
    ("Ctrl+wheel", "Zoom at the pointer"),
    ("Middle click", "Actual size and back"),
    ("Drag", "Move a zoomed image"),
    ("Side buttons", "Previous and next"),
    ("Top or bottom edge", "Show the controls"),
    ("Esc", "Leave fullscreen, then playlists"),
)

GROUPS = ("Move", "Auto-play", "View", "Image", "Window")
