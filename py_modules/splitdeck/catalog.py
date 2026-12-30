"""Short-lived, bounded snapshots of filesystem discovery; never used as launch authority."""
from copy import deepcopy
import threading
import time


class SnapshotCache:
    def __init__(self, ttl=2.0, clock=time.monotonic):
        self.ttl, self.clock = ttl, clock
        self._lock = threading.RLock()
        self._items = {}

    def clear(self):
        with self._lock:
            self._items.clear()

    def get(self, key, load):
        # Discovery runs in a worker. Serialize concurrent misses instead of scanning twice.
        with self._lock:
            item = self._items.get(key)
            if item is not None and self.clock() - item[0] < self.ttl:
                return deepcopy(item[1])
            value = load()  # errors are never cached
            if len(self._items) >= 4:
                self._items.clear()
            self._items[key] = (self.clock(), deepcopy(value))
            return value
