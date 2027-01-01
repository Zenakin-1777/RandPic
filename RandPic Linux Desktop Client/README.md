# RandPic Desktop

RandPic for Linux Mint: shows full-size images from your imgserve server in random order. It does
what the Android app does and speaks the same API (v1.1), so the server needs no changes.

## Install

Linux Mint 22 or newer:

```sh
sudo apt install ./randpic_1.0.0_all.deb
```

Everything it depends on comes from Mint's own repositories. RandPic then appears in the menu under
Graphics. To remove it: `sudo apt remove randpic`.

On first start, choose an app password, then enter the server address and the shared secret (on the
server: `sudo cat /etc/imgserve/secret`). **Save and test** tells you whether it works.

## What the desktop version adds

| Area | Features |
|------|----------|
| Fullscreen | Starts in fullscreen, on the monitor you choose. `M` moves to the next monitor. Pointer and controls hide themselves; the screen stays on. Leaving puts the window back where it was. |
| Wide monitors | One, two or three images side by side. Black or blurred backdrop. Fit, fill or actual size. |
| Looking closer | Zoom at the pointer up to 1600%, drag to move, rotate. Every pixel is loaded once you zoom in. |
| Auto-play | 1 to 600 seconds, optional crossfade. Waits for slow images, and while you are zoomed in. |
| Getting around | Position bar over the whole playlist, go to a number, jump by 10, first and last. |
| Mouse | Wheel, side buttons and middle click. High-resolution wheels are handled. |
| Files | Save, save as, copy, open in your image viewer, set as wallpaper (Cinnamon, MATE, GNOME). |
| Playlists | Progress on every row, duplicate, number keys 1 to 9 to play. |
| Privacy | Locks with the desktop, on suspend, after minimising, or at once with `Ctrl+L`. |
| Command line | `randpic --last`, `randpic --play "Name" --monitor DP-1 --autoplay 10`; see `man randpic`. |

The marks next to the image counter show how many upcoming images are ready to appear instantly.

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
| `Esc`, `Q` | Leave fullscreen; back to playlists |

## Where things are kept

| What | Where |
|------|-------|
| Shared secret | Your desktop keyring. Never in a file. |
| Settings, playlists, password hash | `~/.config/randpic/config.json` (readable by you only) |
| Downloaded images | `~/.cache/randpic/images`, 2 GB by default, adjustable in Settings |
| Saved images | `~/Pictures/RandPic`, adjustable in Settings |

The app password keeps people out of the app. It does not encrypt the image cache: anyone who can
read your home folder can read cached images. Set the cache to Off in Settings if that matters.

## Formats

JPEG, PNG, GIF (animated), WebP (animated), BMP and TIFF always work. HEIC and AVIF use the system's
GTK image loaders, which the package recommends and `apt` installs by default. Other formats start
working when their GTK loader is installed.

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| "The server closed the connection" | Wrong secret, a wrong clock, or a proxy that rewrites addresses. Behind Nginx Proxy Manager the message usually says which one. |
| "The security certificate couldn't be verified" | A private certificate authority. Install its certificate in the system store (`update-ca-certificates`). |
| You are asked for the secret at every start | No keyring is running. Install `gnome-keyring` and log in again. |
| Anything else | Run `randpic --verbose` in a terminal. The secret is never logged. |

## Development

```sh
sudo apt install python3-pyqt6 python3-pyqt6.qtsvg python3-httpx python3-secretstorage \
    python3-gi gir1.2-gdkpixbuf-2.0 qt6-image-formats-plugins python3-pytest imagemagick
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
