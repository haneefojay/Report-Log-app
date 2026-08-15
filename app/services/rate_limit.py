from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic


@dataclass
class FixedWindowRateLimiter:
    """Small per-process safeguard.

    Production edge/WAF limits remain the primary control.
    """

    limit: int
    window_seconds: int
    _requests: dict[str, deque[float]] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock)

    def try_acquire(self, key: str) -> int | None:
        """Return retry seconds when blocked, otherwise record and allow the request."""

        now = monotonic()
        with self._lock:
            request_times = self._requests.setdefault(key, deque())
            oldest_allowed = now - self.window_seconds
            while request_times and request_times[0] <= oldest_allowed:
                request_times.popleft()
            if len(request_times) >= self.limit:
                return max(1, int(self.window_seconds - (now - request_times[0])))
            request_times.append(now)
        return None
