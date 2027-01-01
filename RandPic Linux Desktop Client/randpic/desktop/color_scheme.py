"""Whether the desktop is set to a dark appearance."""

from __future__ import annotations


def prefers_dark() -> bool:
    try:
        from gi.repository import Gio
    except ImportError:
        return False
    source = Gio.SettingsSchemaSource.get_default()

    def read(schema: str, key: str) -> str:
        found = source.lookup(schema, True) if source else None
        return Gio.Settings.new(schema).get_string(key) if found and found.has_key(key) else ""

    # Mint's own light/dark switch, then the theme name for desktops that lack one.
    preference = read("org.x.apps.portal", "color-scheme")
    if preference in ("prefer-dark", "prefer-light"):
        return preference == "prefer-dark"
    for schema in ("org.cinnamon.desktop.interface", "org.mate.interface"):
        if theme := read(schema, "gtk-theme"):
            return "dark" in theme.lower()
    return read("org.gnome.desktop.interface", "color-scheme") == "prefer-dark"
