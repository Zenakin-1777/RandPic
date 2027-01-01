# RandPic for Android 6.1

Shows images and videos from your imgserve server one at a time, in random order. Playlists choose which folders, and
which part of each, are shuffled together.

- **Videos need imgserve 1.2, and folders inside other folders need 1.3.** With an older server the app works
  without them.
- Building: see [BUILD-NOTES.md](BUILD-NOTES.md).

## New in 6.1

- **Folders at any depth** can be chosen in the playlist editor. Tap a folder to see those inside it. A folder always
  includes everything beneath it; the folders inside one you chose are marked as included. **Find a folder** searches
  all of them by name, or by path if you type a slash.
- The editor says so if the server has no videos, is still looking for them, or is too old for them.
- The viewer's overlay shows which folder a file is in.
- **App icon**, the same as on Linux, also as a themed icon on Android 13 and later.

## New in 6.0

**Videos**
- Built-in player: seek bar, 10-second jumps, speed from 0.5× to 2×, sound, turning the screen.
- In the playlist editor images and videos of a folder are chosen separately, each with its own page range.
- The start of the next two videos is loaded ahead (only on Wi-Fi unless you allow mobile data).
- Going back to a video continues it where you left it.

**Fewer accidents** (Settings → Gestures)
- Choose whether taps, swipes or both change the item, and how long a swipe must be.
- Touches at the very edge of the screen are ignored.
- Leaving takes two back gestures. The arrow on screen still leaves at once.
- The lock at the top of the viewer ignores all touches until you hold **Hold to unlock**.
- Videos start silent. The sound button or the volume-up key turns the sound on.

## Gestures

| Gesture | On an image | On a video |
|---------|-------------|------------|
| Tap | Right: next. Left 30%: previous | Show or hide the controls |
| Double tap | Counts as two taps | Sides: jump 10 seconds. Middle: pause or play |
| Hold | Show or hide the overlay | Double speed while held |
| Swipe | Left: next. Right: previous | The same |

If you prefer taps to change the item on videos too, set **Tapping a video** to **Changes the item**.

## Upgrading from 5.0 or 6.0

Install over the old version: the signing key, `applicationId` and storage are unchanged, so the server address, secret,
password and playlists stay. Existing playlists contain images only until you edit them.
