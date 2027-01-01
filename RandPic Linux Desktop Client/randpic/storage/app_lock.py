"""The app password: salted PBKDF2, with growing delays after repeated wrong attempts."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

MIN_PASSWORD_LENGTH = 4
FREE_ATTEMPTS = 3
FIRST_DELAY_SECONDS = 5
MAX_DELAY_SECONDS = 300
# More than the specification's 150,000: a desktop CPU does this in a fraction of a second.
ITERATIONS = 600_000


@dataclass(frozen=True)
class LockState:
    salt: str
    digest: str
    iterations: int
    failures: int = 0
    locked_until: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return {
            "salt": self.salt,
            "hash": self.digest,
            "iterations": self.iterations,
            "failures": self.failures,
            "lockedUntil": self.locked_until,
        }

    @classmethod
    def from_json(cls, data: Any) -> LockState | None:
        try:
            state = cls(
                str(data["salt"]),
                str(data["hash"]),
                int(data["iterations"]),
                int(data["failures"]),
                float(data["lockedUntil"]),
            )
            bytes.fromhex(state.salt), bytes.fromhex(state.digest)
        except (KeyError, TypeError, ValueError):
            return None
        return state if state.iterations > 0 else None


def create(password: str, iterations: int = ITERATIONS) -> LockState:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    salt = secrets.token_bytes(16)
    return LockState(salt.hex(), _digest(password, salt, iterations).hex(), iterations)


def seconds_until_allowed(state: LockState, now: Callable[[], float] = time.time) -> float:
    # The cap also covers a clock that was set back since the last attempt.
    return min(max(0.0, state.locked_until - now()), MAX_DELAY_SECONDS)


def attempt(
    state: LockState, password: str, now: Callable[[], float] = time.time
) -> tuple[bool, LockState]:
    """Check a password. Always store the returned state: it counts the failures."""
    if seconds_until_allowed(state, now) > 0:
        return False, state
    actual = _digest(password, bytes.fromhex(state.salt), state.iterations)
    if hmac.compare_digest(actual, bytes.fromhex(state.digest)):
        return True, replace(state, failures=0, locked_until=0.0)
    failures = state.failures + 1
    delay = 0
    if failures > FREE_ATTEMPTS:
        doublings = min(failures - FREE_ATTEMPTS - 1, 16)
        delay = min(FIRST_DELAY_SECONDS * 2**doublings, MAX_DELAY_SECONDS)
    return False, replace(state, failures=failures, locked_until=now() + delay if delay else 0.0)


def _digest(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
