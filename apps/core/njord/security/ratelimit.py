import time
from collections import deque
from collections.abc import Callable


class RateLimited(Exception):
    pass


class LoginRateLimiter:
    """In-memory sliding window. Each check() counts as one attempt.

    Idle keys are forgotten and the number of keys is capped, so an attacker who sends a new
    username with every request cannot make the table grow without bound.
    """

    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: int = 300,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self.clock = clock
        self.max_keys = max_keys
        self._attempts: dict[str, deque[float]] = {}
        self._last_sweep = clock()

    def _sweep(self, now: float) -> None:
        self._last_sweep = now
        for key in [k for k, q in self._attempts.items() if not q or now - q[-1] >= self.window]:
            del self._attempts[key]

    def check(self, key: str) -> None:
        now = self.clock()
        if len(self._attempts) >= self.max_keys or now - self._last_sweep >= self.window:
            self._sweep(now)
        attempts = self._attempts.get(key)
        if attempts is None:
            if len(self._attempts) >= self.max_keys:  # still full of live keys: drop the oldest
                oldest = min(self._attempts, key=lambda k: self._attempts[k][-1])
                del self._attempts[oldest]
            attempts = self._attempts[key] = deque()
        while attempts and now - attempts[0] >= self.window:
            attempts.popleft()
        if len(attempts) >= self.max_attempts:
            raise RateLimited("too many attempts, try again later")
        attempts.append(now)

    def blocked(self, key: str) -> bool:
        """Whether `key` is over the limit now, without counting an attempt."""
        now = self.clock()
        attempts = self._attempts.get(key, ())
        return sum(1 for t in attempts if now - t < self.window) >= self.max_attempts

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)
