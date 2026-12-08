from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Small in-process limiter for a single API worker."""

    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        with self._lock:
            events = self._events[key]
            cutoff = current - self.window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(current)
            if len(self._events) > 1024:
                stale = [name for name, values in self._events.items() if not values]
                for name in stale:
                    self._events.pop(name, None)
            return True


def actor_digest(actor: str | None) -> str | None:
    if not actor:
        return None
    return hashlib.sha256(actor.encode("utf-8")).hexdigest()[:16]


class MetricsRegistry:
    """Minimal in-process Prometheus counter registry."""

    def __init__(self) -> None:
        self._counters: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def increment(self, name: str, value: int = 1) -> None:
        if value < 1:
            raise ValueError("metric increment value must be positive")
        with self._lock:
            self._counters[name] += value

    def render_prometheus(self) -> str:
        with self._lock:
            counters = dict(sorted(self._counters.items()))
        lines = [
            "# HELP mkh_events_total Markdown Knowledge Hub event counters.",
            "# TYPE mkh_events_total counter",
        ]
        for name, value in counters.items():
            safe_name = name.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'mkh_events_total{{event="{safe_name}"}} {value}')
        lines.append("")
        return "\n".join(lines)
