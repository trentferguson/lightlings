from __future__ import annotations

import threading
import time
from collections.abc import Callable


class TokenBucket:
    # One per process, shared by every user's Bungie calls: Bungie throttles per API key,
    # not per player. Background syncs may only spend the top half of the bucket, so a
    # tap on "Sync now" never waits behind a queue of scheduled ones.
    def __init__(
        self,
        rate: float,
        capacity: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rate = rate
        self.capacity = capacity if capacity is not None else max(rate, 1.0)
        self._clock = clock
        self._sleep = sleep
        self._tokens = self.capacity
        self._updated = clock()
        self._lock = threading.Lock()

    def take(self, background: bool = False) -> float:
        # Blocks until a request may go out; returns how long it waited
        floor = self.capacity / 2 if background else 0.0
        waited = 0.0
        while True:
            with self._lock:
                now = self._clock()
                self._tokens = min(
                    self.capacity, self._tokens + (now - self._updated) * self.rate
                )
                self._updated = now
                if self._tokens >= floor + 1:
                    self._tokens -= 1
                    return waited
                wait = (floor + 1 - self._tokens) / self.rate
            self._sleep(wait)
            waited += wait
