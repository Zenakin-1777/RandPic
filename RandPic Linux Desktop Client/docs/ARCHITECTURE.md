# Architecture

The layers follow section 4 of the client specification. Dependencies point downwards only.

```
 ui/             screens: lock · home · editor · settings · slideshow (page, canvas, hud, commands)
 services.py     the long-lived objects the screens share
 ├─ imaging/     loader (plan, prefetch, memory cache) · decoder
 ├─ storage/     settings and playlists · keyring · app password · paths
 ├─ desktop/     D-Bus · wallpaper · single instance · Qt event-loop bridge
 └─ core/        engine · client · signing · tasks · disk cache · models · errors   (no Qt)
```

| Module | Responsibility |
|--------|----------------|
| `core/signing.py` | HMAC signature; asserted against the shared test vector |
| `core/client.py` | One signed HTTP client for API calls and images; turns failures into readable errors |
| `core/engine.py` | Walks the session: windows, resume, reshuffle, 410 recovery, cursor reporting |
| `core/tasks.py` | Worker threads with priorities and cancellation |
| `core/disk_cache.py` | Original files on disk, least recently used dropped first |
| `imaging/loader.py` | Keeps what is wanted ready; cancels what no longer is |
| `imaging/decoder.py` | Decodes at display size; orientation, colour profiles, animation, blurred backdrop |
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
| decode | 2 to 4, one kept free of prefetching | `QImageReader`, which releases Python's global lock |

The HTTP client allows 12 connections. The limits on prefetching mean the image on screen never waits
behind upcoming ones.

## Showing an image

1. The engine changes `position` at once and tells the page.
2. The page passes the loader a plan: images in view, then the next N, then the previous few.
3. The loader starts what is missing, reorders what is waiting and cancels the rest. A file comes from
   the disk cache or the server, is decoded at the size of its space on screen, and is kept in memory.
4. If an image takes longer than 350 ms a spinner appears; until then the previous one stays.
5. Zooming beyond the decoded size fetches every pixel in the background and swaps it in.

Decoding waits until the window has its final size, so entering fullscreen doesn't decode twice.

## Failures

| Failure | Behaviour |
|---------|-----------|
| 410 on items or an image | New session, notice, continue. Many 410s at once cause one new session. |
| 404 on a session | New session: silently when resuming, with a notice while walking |
| 404 or a damaged image | Message in its place; navigation and auto-play continue |
| Server unreachable | Panel with the reason, "Try again" and "Back to playlists" |
| Connection dropped | One more attempt with a fresh nonce (never for POST), then the secret/clock hint |
| Keyring missing | Secret is kept in memory until the app closes, and the user is told |
| Damaged settings file | Moved to `config.damaged.json`; the app starts fresh |

## Conformance

Every item in section 11 of the client specification is covered by a test in `tests/`.
