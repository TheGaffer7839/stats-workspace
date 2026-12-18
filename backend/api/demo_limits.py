"""Process-local quota for a single-instance public demo, not a distributed limiter."""
from collections import deque
from threading import Lock
from time import monotonic


class DemoQuota:
    def __init__(self, maximum=120, window_seconds=3600, clock=monotonic):
        self.maximum = max(1, min(1000, maximum))
        self.window = window_seconds
        self.clock = clock
        self.timestamps = deque()
        self.lock = Lock()

    def allow(self):
        with self.lock:
            now = self.clock()
            while self.timestamps and self.timestamps[0] <= now - self.window:
                self.timestamps.popleft()
            if len(self.timestamps) >= self.maximum:
                return False
            self.timestamps.append(now)
            return True


def positive_limit(raw, default):
    try:
        return max(1, min(1000, int(raw)))
    except (TypeError, ValueError):
        return default
