"""Keeps requests under the TMS limit, which applies to each API key."""

import asyncio
import time
from collections import deque


class RateLimiter:
    """Allows `limit` requests per key in any `window` seconds. Others wait.

    Counts this process only. If several share a key, the TMS may still answer 429,
    which the adapters handle by waiting.
    """

    def __init__(self, limit: int, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._sent: dict[str, deque[float]] = {}

    async def wait(self, key: str) -> None:
        while True:
            now = time.monotonic()
            self._forget_before(now - self.window)
            sent = self._sent.setdefault(key, deque())
            if len(sent) < self.limit:
                sent.append(now)
                return
            await asyncio.sleep(sent[0] + self.window - now)

    def _forget_before(self, cutoff: float) -> None:
        for key, sent in list(self._sent.items()):
            while sent and sent[0] <= cutoff:
                sent.popleft()
            if not sent:
                del self._sent[key]
