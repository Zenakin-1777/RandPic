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

    @property
    def for_video(self) -> bool:
        """Only means something while a video is in view."""
        return self.group == "Video"


COMMANDS = (
    Command("next", "Next", "Move", ("Right", "Space"), "next", repeats=True),
    Command("previous", "Previous", "Move", ("Left",), "previous", repeats=True),
    Command("forward_10", "Forward 10", "Move", ("PgDown",), repeats=True),
    Command("back_10", "Back 10", "Move", ("PgUp",), repeats=True),
    Command("first", "First", "Move", ("Home",)),
    Command("last", "Last", "Move", ("End",)),
    Command("jump", "Go to number", "Move", ("G",)),
    Command("reshuffle", "Start over, reshuffled", "Move", ("Ctrl+R",), "shuffle"),
    Command("autoplay", "Auto-play", "Auto-play", ("P",), "autoplay", checkable=True),
    Command("slower", "Slower", "Auto-play", ("[",), "minus", repeats=True),
    Command("faster", "Faster", "Auto-play", ("]",), "plus", repeats=True),
    Command("fullscreen", "Fullscreen", "View", ("F", "F11"), "enter_fullscreen", checkable=True),
    Command("next_monitor", "Move to the next monitor", "View", ("Shift+M",)),
    Command("columns_1", "One at a time", "View", ("Ctrl+1",), "one", checkable=True),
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
    Command("save", "Save", "File", ("Ctrl+S",), "save"),
    Command("save_as", "Save as…", "File", ("Ctrl+Shift+S",)),
    Command("copy", "Copy", "File", ("Ctrl+C",)),
    Command("open", "Open in another program", "File", ("O",)),
    Command("wallpaper", "Use as wallpaper", "File"),
    Command("info", "Details", "File", ("I",), "info", checkable=True),
    Command("play_pause", "Play or pause", "Video", ("K",), "pause"),
    Command("skip_back", "Skip back", "Video", ("Shift+Left",), "skip_back", repeats=True),
    Command("skip_forward", "Skip ahead", "Video", ("Shift+Right",), "skip_forward", repeats=True),
    Command("restart", "From the start", "Video", ("Shift+Home",)),
    Command("mute", "Sound", "Video", ("M",), "sound_off", checkable=True),
    Command("louder", "Louder", "Video", ("Up",), repeats=True),
    Command("quieter", "Quieter", "Video", ("Down",), repeats=True),
    Command("speed_down", "Play slower", "Video", ("<",), repeats=True),
    Command("speed_up", "Play faster", "Video", (">",), repeats=True),
    Command("speed_normal", "Normal speed", "Video", ("Backspace",)),
    Command("frame_back", "Previous frame", "Video", (",",), repeats=True),
    Command("frame_forward", "Next frame", "Video", (".",), repeats=True),
    Command("repeat", "Repeat", "Video", ("L",), "repeat", checkable=True),
    Command("repeat_part", "Repeat a part", "Video", ("Shift+L",)),
    Command("audio_track", "Next audio track", "Video", ("A",)),
    Command("subtitles", "Next subtitles", "Video", ("C",)),
    Command("save_frame", "Save this frame", "Video", ("Ctrl+Alt+S",)),
    Command("shield", "Ignore mouse and keys", "Window", ("Ctrl+K",), "shield"),
    Command("pin", "Keep controls visible", "Window", ("H",), checkable=True),
    Command("help", "Keyboard shortcuts", "Window", ("F1", "?"), "keyboard", checkable=True),
    Command("leave", "Back to playlists", "Window", ("Q",), "back"),
    Command("lock", "Lock", "Window", ("Ctrl+L",), "lock"),
)

# Not commands of their own, but worth listing next to them.
MOUSE_HELP = (
    ("Click", "Next (left side: previous)"),
    ("Click a video", "Play or pause"),
    ("Double-click a video", "Fullscreen"),
    ("Wheel", "Next and previous"),
    ("Ctrl+wheel", "Zoom at the pointer"),
    ("Middle click", "Actual size and back"),
    ("Drag", "Move what is zoomed"),
    ("Side buttons", "Previous and next"),
    ("Top or bottom edge", "Show the controls"),
    ("Esc", "Leave fullscreen, then playlists"),
)

GROUPS = ("Move", "Auto-play", "View", "Video", "File", "Window")
