# RandPic Desktop

RandPic for Linux Mint: shows full-size images and videos from your imgserve server in random order.
It does what the Android app does and speaks the same API.

Videos need imgserve 1.2, and choosing folders inside other folders needs 1.3. With an older server the app works
without them.

## Install

Linux Mint 22 or newer:

```sh
sudo apt install ./randpic_1.2.0_all.deb
```

To upgrade, install the new version over the old one with the same command. Settings, playlists,
password and secret stay. Existing playlists contain images only until you edit them.

Everything it depends on comes from Mint's own repositories. RandPic then appears in the menu under
Graphics. To remove it: `sudo apt remove randpic`.

On first start, choose an app password, then enter the server address and the shared secret (on the
server: `sudo cat /etc/imgserve/secret`). **Save and test** tells you whether it works.

## New in 1.2

- **Folders at any depth** can be chosen in the playlist editor. Click a folder to see those inside it. A folder
  always includes everything beneath it; ticking one shows the folders inside as included. **Find a folder**
  searches all of them by name, or by path if you type a slash.
- The editor says so if the server has no videos, is still looking for them, or is too old for them.
- The bar at the top and the details show the folder a file is in, not only the top-level one.

## New in 1.1

- **Videos**, played inside the app and shuffled together with the images, or on their own. In the
  playlist editor every folder has separate boxes for its images and its videos, each with its own
  page range.
- **Fewer accidents**: a click on a video pauses it instead of leaving it, videos start silent,
  clicks and the wheel can be switched off for moving on, Esc can be made to need two presses, and
  `Ctrl+K` ignores mouse and keyboard until you press it again.
- **Changed key**: `M` now switches the sound. Moving to the next monitor is `Shift+M`.

## What the desktop version adds

| Area | Features |
|------|----------|
| Fullscreen | Starts in fullscreen, on the monitor you choose. `M` moves to the next monitor. Pointer and controls hide themselves; the screen stays on. Leaving puts the window back where it was. |
| Videos | Everything your graphics card or processor can decode: MP4, MKV, WebM, MOV, AVI and more. Seek bar, 0.25× to 4×, single frames, repeating a part, audio and subtitle tracks. Continues where you left it when you come back to it. |
| Wide monitors | One, two or three images or videos side by side; the one you point at is heard. Black or blurred backdrop. Fit, fill or actual size. |
| Looking closer | Zoom at the pointer up to 1600%, drag to move, rotate, for videos too. Every pixel is loaded once you zoom in. |
| Auto-play | 1 to 600 seconds, optional crossfade. Waits for slow images, for videos to end, and while you are zoomed in. |
| Getting around | Position bar over the whole playlist, go to a number, jump by 10, first and last. |
| Mouse | Wheel, side buttons and middle click. High-resolution wheels are handled. |
| Files | Save, save as, copy (of a video: the frame on screen), open in another program, set as wallpaper (Cinnamon, MATE, GNOME). |
| Playlists | Progress on every row, duplicate, number keys 1 to 9 to play. |
| Privacy | Locks with the desktop, on suspend, after minimising, or at once with `Ctrl+L`. |
| Command line | `randpic --last`, `randpic --play "Name" --monitor DP-1 --autoplay 10`; see `man randpic`. |

The marks next to the counter show how many upcoming items are ready to appear instantly.

## Controls

Press `F1` during a slideshow for the full list. The ones to know:

| Input | Does |
|-------|------|
| Click, `→`, `Space`, wheel down | Next |
| Click on the left 30%, `←`, wheel up | Previous |
| Pointer to the top or bottom edge | Show the controls (`H` keeps them) |
| Right click | Menu |
| `Ctrl`+wheel, `+`, `-`, `0` | Zoom in, out, reset |
| Middle click | Actual size and back |
| `P`, `[`, `]` | Auto-play, slower, faster |
| `Ctrl+1`, `Ctrl+2`, `Ctrl+3` | One, two or three images |
| `F`, `M` | Fullscreen, next monitor |
| `Ctrl+K` | Ignore mouse and keys, until pressed again |
| `Esc`, `Q` | Leave fullscreen; back to playlists |

On a video, these are different or added:

| Input | Does |
|-------|------|
| Click, `Space`, `K` | Pause and play |
| Double-click | Fullscreen |
| `Shift+←`, `Shift+→` | Skip 10 seconds (adjustable) |
| `M`, `↑`, `↓` | Sound on or off, louder, quieter |
| `<`, `>`, `Backspace` | Slower, faster, normal speed |
| `,`, `.` | Previous and next frame |
| `L`, `Shift+L` | Repeat the video; mark a part to repeat (start, end, off) |
| `A`, `C` | Next audio track, next subtitles |
| `Ctrl+Alt+S` | Save the frame on screen |

What clicks and the wheel do is up to you: Settings, Mouse and keys.

## Where things are kept

| What | Where |
|------|-------|
| Shared secret | Your desktop keyring. Never in a file. |
| Settings, playlists, password hash | `~/.config/randpic/config.json` (readable by you only) |
| Downloaded images | `~/.cache/randpic/images`, 2 GB by default, adjustable in Settings |
| Videos | Not kept on disk; only what is being played is held in memory |
| Saved files | `~/Pictures/RandPic`, adjustable in Settings |

The app password keeps people out of the app. It does not encrypt the image cache: anyone who can
read your home folder can read cached images. Set the cache to Off in Settings if that matters.

## Formats

JPEG, PNG, GIF (animated), WebP (animated), BMP and TIFF always work. HEIC and AVIF use the system's
GTK image loaders, which the package recommends and `apt` installs by default. Other formats start
working when their GTK loader is installed.

Videos are decoded by libmpv, so whatever plays in mpv plays here. HEVC and other formats that need
extra codecs work if Mint's multimedia codecs are installed (`sudo apt install mint-meta-codecs`).

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| "The server closed the connection" | Wrong secret, a wrong clock, or a proxy that rewrites addresses. Behind Nginx Proxy Manager the message usually says which one. |
| "The security certificate couldn't be verified" | A private certificate authority. Install its certificate in the system store (`update-ca-certificates`). |
| You are asked for the secret at every start | No keyring is running. Install `gnome-keyring` and log in again. |
| Videos show stripes, wrong colours or nothing | A graphics driver problem. Turn off "Decode with the graphics card" in Settings, Videos. |
| "Videos need OpenGL" | No working graphics driver, common in virtual machines without 3D support. |
| Anything else | Run `randpic --verbose` in a terminal. The secret is never logged. |

## Development

```sh
sudo apt install python3-pyqt6 python3-pyqt6.qtsvg python3-httpx python3-secretstorage \
    python3-gi gir1.2-gdkpixbuf-2.0 qt6-image-formats-plugins \
    python3-mpv python3-pytest imagemagick
python3 -m randpic                # run from this folder
python3 -m pytest                 # tests; they start their own stand-in server
packaging/build_deb.sh            # writes dist/randpic_<version>_all.deb
```

`ruff check .` and `mypy` are configured in `pyproject.toml`.

To try the app without your server, serve any folder of folders:

```sh
python3 tools/fake_imgserve.py --media ~/Pictures
```

See `docs/ARCHITECTURE.md` for how it fits together and `docs/DECISIONS.md` for why.
