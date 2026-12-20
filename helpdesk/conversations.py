"""Short-term memory for follow-up questions. Held in memory only and forgotten after 30 minutes without a message."""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from collections.abc import Callable

from .answer import Turn


class Conversations:
    def __init__(self, *, max_turns: int = 3, ttl: float = 1800, max_open: int = 1000,
                 clock: Callable[[], float] = time.time):
        self._max_turns, self._ttl, self._max_open, self._clock = max_turns, ttl, max_open, clock
        self._open: OrderedDict[str, tuple[float, list[Turn]]] = OrderedDict()

    def get(self, conversation: str | None) -> tuple[str, list[Turn]]:
        """The turns of a known conversation, or a new id. An unknown id is never adopted from the visitor."""
        self.expire()
        if conversation in self._open:
            return conversation, list(self._open[conversation][1])
        return secrets.token_urlsafe(16), []

    def add(self, conversation: str, turn: Turn) -> None:
        turns = [*self._open.get(conversation, (0.0, []))[1], turn][-self._max_turns:]
        self._open[conversation] = (self._clock(), turns)
        self._open.move_to_end(conversation)
        while len(self._open) > self._max_open:
            self._open.popitem(last=False)

    def expire(self) -> None:
        """Forgets what is too old. The server also calls it every minute, so nothing waits for the next question."""
        limit = self._clock() - self._ttl
        while self._open:
            key, (last, _) = next(iter(self._open.items()))
            if last > limit:
                return
            del self._open[key]
