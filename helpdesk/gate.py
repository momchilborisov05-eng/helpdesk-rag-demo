"""The password of the owner's page. A session is a random key; the server keeps only its hash, in memory."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable


def _hash(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()


class Gate:
    def __init__(self, password: str, *, hours: float = 12, clock: Callable[[], float] = time.time):
        self.seconds = int(hours * 3600)
        self._password, self._clock = _hash(password), clock
        self._open: dict[bytes, float] = {}

    def enter(self, password: str) -> str | None:
        if not hmac.compare_digest(_hash(password), self._password):
            return None
        now = self._clock()
        self._open = {k: until for k, until in self._open.items() if until > now}
        key = secrets.token_urlsafe(32)
        self._open[_hash(key)] = now + self.seconds
        return key

    def knows(self, key: str | None) -> bool:
        return bool(key) and self._open.get(_hash(key), 0) > self._clock()

    def leave(self, key: str | None) -> None:
        self._open.pop(_hash(key or ""), None)
