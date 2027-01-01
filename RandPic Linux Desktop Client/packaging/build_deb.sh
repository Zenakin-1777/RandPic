#!/bin/sh
# Builds dist/randpic_<version>_all.deb. Needs only dpkg-deb, which Mint always has.
set -eu

cd "$(dirname "$0")/.."
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' randpic/__init__.py)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
chmod 755 "$root"
umask 022

share="$root/usr/share"
mkdir -p "$root/DEBIAN" "$root/usr/bin" "$share/randpic" "$share/applications" \
    "$share/icons/hicolor/scalable/apps" "$share/doc/randpic" "$share/man/man1"

cp -r randpic "$share/randpic/"
find "$share/randpic" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$share/randpic" -type f -exec chmod 644 {} +
cat > "$root/usr/bin/randpic" <<'EOF'
#!/usr/bin/python3 -P
import sys

sys.path.insert(0, "/usr/share/randpic")

from randpic.app import main

sys.exit(main())
EOF
chmod 755 "$root/usr/bin/randpic"
install -m 644 packaging/randpic.desktop "$share/applications/randpic.desktop"
install -m 644 packaging/randpic.svg "$share/icons/hicolor/scalable/apps/randpic.svg"
gzip -9nc packaging/randpic.1 > "$share/man/man1/randpic.1.gz"
install -m 644 README.md "$share/doc/randpic/README.md"
install -m 644 packaging/copyright "$share/doc/randpic/copyright"
gzip -9nc packaging/changelog > "$share/doc/randpic/changelog.gz"

cat > "$root/DEBIAN/control" <<EOF
Package: randpic
Version: $version
Section: graphics
Priority: optional
Architecture: all
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Maintainer: Robert <randpic@localhost>
Depends: python3 (>= 3.11), python3-pyqt6, python3-pyqt6.qtsvg, python3-httpx, python3-secretstorage, python3-gi, gir1.2-gdkpixbuf-2.0, qt6-image-formats-plugins, python3-mpv, libmpv2
Recommends: gnome-keyring, heif-gdk-pixbuf, libavif-gdk-pixbuf
Description: Fullscreen random image and video viewer for imgserve
 Shows full-size images and videos from a private imgserve server in random
 order, with instant forward and back, playlists that resume where you stopped,
 a built-in video player, side by side layouts, zoom, auto-play and support for
 several monitors.
EOF

mkdir -p dist
dpkg-deb --root-owner-group --build "$root" "dist/randpic_${version}_all.deb"
