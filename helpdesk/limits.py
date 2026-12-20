"""What keeps the public demo from spending more than planned: visitor limits and a daily spend cap.

Everything is in memory and belongs to one process, so the app must run as a single replica. A restart clears the
counters; the monthly limit set on the workspace in the Claude Console is the one that always holds.
"""

from __future__ import annotations

import ipaddress
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field

# US dollars per million tokens: input, output. Source: Anthropic price list, 2026-12.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.1, 0.5),
}
DEAREST = (10.0, 50.0)  # for a model that is not in the table: better to stop early than to overspend
MAX_TRACKED_VISITORS = 20_000


def call_cost(model: str, usage) -> float:
    """Dollars for one API call. When a fallback model stepped in, each attempt is priced at its own rate."""
    attempts = [i for i in (getattr(usage, "iterations", None) or []) if getattr(i, "input_tokens", None) is not None]
    total = 0.0
    for part in attempts or [usage]:
        price_in, price_out = PRICES.get(getattr(part, "model", None) or model, DEAREST)
        # Cache traffic is priced as a cache write (1.25x input), the dearest case. This app does not use caching.
        cached = (part.cache_creation_input_tokens or 0) + (part.cache_read_input_tokens or 0)
        total += (part.input_tokens * price_in + cached * 1.25 * price_in + part.output_tokens * price_out) / 1e6
    return total


def worst_case_cost(input_chars: int, max_tokens: int) -> float:
    """An upper bound before the call: two tokens for every three characters, full output, and one fallback attempt."""
    price_in, price_out = PRICES["claude-opus-5"]
    return 2 * ((input_chars * 2 / 3 + 1500) * price_in + max_tokens * price_out) / 1e6


@dataclass
class Budget:
    """A daily cap in dollars (UTC). Money is reserved before a call and corrected to the real cost after it."""

    daily_usd: float
    clock: Callable[[], float] = time.time
    _day: int = -1
    _spent: float = 0.0
    _open: dict[int, tuple[int, float]] = field(default_factory=dict)
    _next: int = 0

    def _roll(self) -> int:
        day = int(self.clock() // 86_400)
        if day != self._day:
            self._day, self._spent = day, 0.0
        return day

    @property
    def spent_today(self) -> float:
        self._roll()
        return self._spent

    def reserve(self, amount: float) -> int | None:
        """A ticket for ``settle``, or None when the day's budget could be exceeded."""
        day = self._roll()
        if self._spent + sum(a for _, a in self._open.values()) + amount > self.daily_usd:
            return None
        self._next += 1
        self._open[self._next] = (day, amount)
        return self._next

    def settle(self, ticket: int, actual: float | None) -> None:
        """``actual`` None means the outcome is unknown (a timeout, say): the whole reservation counts as spent."""
        entry = self._open.pop(ticket, None)
        if entry is None:
            return
        self._roll()
        self._spent += entry[1] if actual is None else actual


class VisitorLimiter:
    """For each visitor: ``per_minute`` questions in any 60 seconds, ``per_day`` in any 24 hours, ``at_once`` open."""

    def __init__(self, per_minute: int, per_day: int, clock: Callable[[], float] = time.time, *, at_once: int = 2):
        self._windows = ((60.0, per_minute), (86_400.0, per_day))
        self._clock = clock
        self._at_once = at_once
        self._open: dict[str, int] = {}
        self._seen: OrderedDict[str, deque[float]] = OrderedDict()

    def enter(self, visitor: str) -> bool:
        """Holds a place for one request. Every True needs one ``leave`` when the request is over."""
        if self._open.get(visitor, 0) >= self._at_once:
            return False
        self._open[visitor] = self._open.get(visitor, 0) + 1
        return True

    def leave(self, visitor: str) -> None:
        self._open[visitor] -= 1
        if not self._open[visitor]:
            del self._open[visitor]

    def expire(self) -> None:
        """Forgets visitors whose last question is more than a day old."""
        limit = self._clock() - 86_400
        for visitor in [v for v, times in self._seen.items() if not times or times[-1] <= limit]:
            del self._seen[visitor]

    def take(self, visitor: str) -> int:
        """0 when the question is allowed (and counted), otherwise the seconds to wait."""
        now = self._clock()
        times = self._seen.setdefault(visitor, deque())
        self._seen.move_to_end(visitor)
        while times and times[0] <= now - 86_400:
            times.popleft()
        for window, limit in self._windows:
            if len(times) >= limit and times[-limit] > now - window:
                return max(1, int(times[-limit] + window - now) + 1)
        times.append(now)
        while len(self._seen) > MAX_TRACKED_VISITORS:
            self._seen.popitem(last=False)
        return 0


def visitor_key(peer: str, forwarded_for: str | None, trusted_hops: int) -> str:
    """The address a limit is counted against.

    Only the entry added by our own proxy is believed: the ``trusted_hops``-th from the right. Anything further left
    was sent by the visitor and can be invented. IPv6 visitors are counted per /64, the size one home usually gets.
    """
    address = peer
    if trusted_hops > 0 and forwarded_for:
        entries = [p.strip() for p in forwarded_for.split(",") if p.strip()]
        if len(entries) >= trusted_hops:
            address = entries[-trusted_hops]
    if address.count(":") == 1:  # IPv4 with a port
        address = address.split(":")[0]
    try:
        ip = ipaddress.ip_address(address.strip("[]"))
    except ValueError:
        return "unknown"
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)
