"""The shared secret, kept in the desktop keyring (Secret Service, GNOME Keyring on Mint).

There is deliberately no file fallback. Without a keyring the secret lives in memory until the
app closes, and has to be entered again next time.
"""

from __future__ import annotations

import logging
from contextlib import closing

import secretstorage
from secretstorage.exceptions import SecretStorageException

from randpic import APP_ID, APP_NAME

log = logging.getLogger(__name__)

_ATTRIBUTES = {"application": APP_ID, "kind": "imgserve-shared-secret"}
_LABEL = f"{APP_NAME}: imgserve shared secret"


class SecretStore:
    """Every method may block, for example while the keyring asks to be unlocked."""

    def __init__(self) -> None:
        self._remembered: str | None = None
        self.persistent = True

    def load(self) -> str | None:
        """The secret, or None if there is none or the keyring stays locked."""
        if self._remembered is None:
            try:
                with closing(secretstorage.dbus_init()) as connection:
                    collection = _open(connection)
                    item = next(iter(collection.search_items(_ATTRIBUTES)), None)
                    self._remembered = item.get_secret().decode("utf-8") if item else None
                    self.persistent = True
            except (SecretStorageException, OSError, UnicodeDecodeError) as error:
                self._unavailable(error)
        return self._remembered

    def save(self, secret: str) -> bool:
        """Store the secret. Returns False if it is only remembered until the app closes."""
        self._remembered = secret
        try:
            with closing(secretstorage.dbus_init()) as connection:
                _open(connection).create_item(
                    _LABEL, _ATTRIBUTES, secret.encode("utf-8"), replace=True
                )
                self.persistent = True
        except (SecretStorageException, OSError) as error:
            self._unavailable(error)
        return self.persistent

    def erase(self) -> None:
        self._remembered = None
        try:
            with closing(secretstorage.dbus_init()) as connection:
                for item in _open(connection).search_items(_ATTRIBUTES):
                    item.delete()
        except (SecretStorageException, OSError) as error:
            self._unavailable(error)

    def _unavailable(self, error: Exception) -> None:
        self.persistent = False
        log.warning("the desktop keyring is not available: %s", type(error).__name__)


def _open(connection):
    collection = secretstorage.get_default_collection(connection)
    if collection.is_locked() and collection.unlock():
        raise SecretStorageException("the keyring stayed locked")
    return collection
