# Architecture Decision Records

## ADR-1: Python and PyQt6, from Mint's repositories
**Context:** one maintainer, Linux Mint, large images, custom painting, several monitors.
**Decision:** Python with PyQt6, httpx and SecretStorage, all as distribution packages; a plain `.deb`.
**Rejected:** Electron (heavy for a viewer), GTK 4 (its image widget makes side-by-side layouts, zoom
and prefetch control harder, and Mint's own desktop is GTK 3), Kotlin/Compose Desktop (would share code with the Android
app, but bundles a Java runtime and has no keyring, inhibit or wallpaper integration), Flatpak or pip
(more moving parts for one user's machine).
**Consequences:** security updates arrive through `apt`. Must work with the versions Mint ships
(Qt 6.4 and httpx 0.26 in Mint 22).

## ADR-2: The engine doesn't know about Qt
**Decision:** the slideshow engine gets a task runner, a scheduler and a listener passed in.
**Why:** its behaviour is the specification's section 5, and is tested step by step without a window.

## ADR-3: The loader is told what is wanted, not what to do
**Decision:** each move passes one plan; the loader works out what to start, keep and cancel.
**Why:** fast stepping, resizing and layout changes all become the same operation, and stale work
cannot pile up.

## ADR-4: Cached originals are never revalidated
**Context:** the specification mentions `ETag` revalidation.
**Decision:** use a cached file without asking the server.
**Why:** the URL contains folder, generation and id, so it can't come to mean another image. Rescans
are noticed through the session, not the image.

## ADR-5: HTTP/1.1 with several connections
**Why:** Python's HTTP/2 is pure Python and slower for large files; 12 connections are enough.

## ADR-6: Secret in the keyring, no file fallback
**Context:** the specification requires hardware-backed storage, which Linux desktops don't offer.
**Decision:** Secret Service (GNOME Keyring on Mint), encrypted with the login password. If there is
no keyring the secret is kept in memory only.
**Consequences:** weaker than Android: programs running as the same user can ask an unlocked keyring
for the secret. If this computer is compromised, rotate the secret.

## ADR-7: App lock adapted to a desktop
**Decision:** lock when minimised for a while, when the desktop locks and on suspend. Not when the
window merely loses focus, because a slideshow on a second monitor would keep locking.
**Also:** PBKDF2 with 600,000 iterations instead of 150,000; desktop CPUs are faster. Deleting the
settings file to get around the password also clears the keyring entry.

## ADR-8: Controls appear at the edges
**Decision:** moving the pointer shows the pointer; only the top and bottom edges bring up controls.
**Why:** clicking is the main way to go forward, and controls flashing up at every nudge would cover
the image. This matches the phone, where bars come in from the edge.

## ADR-9: Favourites are left out
**Why:** ids are only valid until the next rescan, so favourites need server support to last. Saving
the original file covers the need meanwhile.
