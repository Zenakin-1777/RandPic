# Architecture

The layers follow section 4 of the client specification. Dependencies point downwards only.

```
 ui/             screens: lock · home · editor · settings · slideshow (page, canvas, videos, hud, …)
 services.py     the long-lived objects the screens share
 ├─ video/       player · pane · stream bridge · library (starts loaded ahead, saving)
 ├─ imaging/     loader (plan, prefetch, memory cache) · decoder
 ├─ storage/     settings and playlists · keyring · app password · paths
 ├─ desktop/     D-Bus · wallpaper · single instance · Qt event-loop bridge
 └─ core/        engine · client · signing · tasks · disk cache · remote file · models · errors   (no Qt)
```

| Module | Responsibility |
|--------|----------------|
| `core/signing.py` | HMAC signature; asserted against the shared test vector |
| `core/client.py` | One signed HTTP client for API calls, images and videos; turns failures into readable errors |
| `core/selection.py` | What is ticked in the playlist editor; a whole folder covers those inside it |
| `core/remote_file.py` | A video on the server as a file that can be read and seeked; continues after interruptions |
| `core/engine.py` | Walks the session: windows, resume, reshuffle, 410 recovery, cursor reporting |
| `core/tasks.py` | Worker threads with priorities and cancellation |
| `core/disk_cache.py` | Original files on disk, least recently used dropped first |
| `imaging/loader.py` | Keeps what is wanted ready; cancels what no longer is |
| `imaging/decoder.py` | Decodes at display size; orientation, colour profiles, animation, blurred backdrop |
| `video/player.py` | libmpv behind plain values and Qt signals |
| `video/pane.py` | Draws a player's picture as an ordinary widget, using OpenGL |
| `video/stream.py` | Answers libmpv's read requests from a `RemoteFile` |
| `video/library.py` | Loads the first 4 MB of the next videos; runs downloads |
| `ui/slideshow/videos.py` | One player per place on screen; sound, speed and resume positions |
| `ui/slideshow/commands.py` | The one table behind shortcuts, menu, tooltips and the shortcut list |
| `ui/main_window.py` | Navigation, fullscreen and monitors, locking |

## Threads

All state lives on the interface thread. Blocking work goes to a `WorkerPool`, whose callbacks are
posted back to the interface thread, so no other locking is needed outside the pools and disk cache.
A cancelled job never calls back.

| Pool | Threads | Work |
|------|---------|------|
| api | 3 | API calls, keyring, password hashing |
| download | 10, at most 6 prefetching | Image files |
| video | 3, at most 1 prefetching | Starts of upcoming videos, saving videos |
| decode | 2 to 4, one kept free of prefetching | `QImageReader`, which releases Python's global lock |

libmpv has threads of its own. They read videos through `StreamBridge`, and report through a Qt signal
that carries the number of the file it is about, so late news about a previous video is dropped.
Commands to libmpv are queued, never waited for: it may be waiting for the interface thread to draw.

The HTTP client allows 16 connections. The limits on prefetching mean the image on screen never waits
behind upcoming ones.

## Showing an image

1. The engine changes `position` at once and tells the page.
2. The page passes the loader a plan: images in view, then the next N, then the previous few.
3. The loader starts what is missing, reorders what is waiting and cancels the rest. A file comes from
   the disk cache or the server, is decoded at the size of its space on screen, and is kept in memory.
4. If an image takes longer than 350 ms a spinner appears; until then the previous one stays.
5. Zooming beyond the decoded size fetches every pixel in the background and swaps it in.

Decoding waits until the window has its final size, so entering fullscreen doesn't decode twice.

## Playing a video

1. The page asks the `VideoDeck` to load the item into its place on screen.
2. The player gives libmpv an address that only `StreamBridge` understands. Reads go to a
   `RemoteFile`: first the part loaded ahead, then one signed range request that stays open while
   reading goes forward. A jump opens a new one.
3. Frames are accepted while the pane is still hidden. When the first is ready the pane replaces what
   was there. Going on turns the last frame into a still image, so nothing flashes black.
4. The canvas works out zoom, pan and rotation for videos as for images, and the pane translates them
   for libmpv. Mouse input always goes to the canvas.

## Failures

| Failure | Behaviour |
|---------|-----------|
| 410 on items, an image or a video | New session, notice, continue. Many 410s at once cause one new session. |
| 404 on a session | New session: silently when resuming, with a notice while walking |
| 404 or a damaged image | Message in its place; navigation and auto-play continue |
| A video can't be opened, or breaks off for good | Message in its place; `K` tries again from the same moment |
| A video's connection drops (also after a long pause) | Continued at the same byte, up to 4 times in a row |
| libmpv or OpenGL missing | Message in the video's place; images work as usual |
| Server older than 1.3 | Only top-level folders in the editor |
| Server older than 1.2 | No video boxes in the editor; playing a playlist with videos says why it can't |
| Server unreachable | Panel with the reason, "Try again" and "Back to playlists" |
| Connection dropped | One more attempt with a fresh nonce (never for POST), then the secret/clock hint |
| Keyring missing | Secret is kept in memory until the app closes, and the user is told |
| Damaged settings file | Moved to `config.damaged.json`; the app starts fresh |

## Conformance

Every item in section 11 of the client specification is covered by a test in `tests/`.
