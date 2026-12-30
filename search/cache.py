"""In-memory TTL query cache invalidated automatically on Drive sync changes."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from typing import Any


class QueryCache:
    """Thread-safe TTL cache keyed by normalized query, top_k, and filters."""

    def __init__(self, enabled: bool = True, ttl_seconds: int = 3600) -> None:
        self.enabled = enabled
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, dict[str, Any]]] = {}

    @staticmethod
    def make_key(query: str, top_k: int, filters: dict[str, Any] | None, include_restricted: bool) -> str:
        payload = {
            "query": " ".join(query.lower().strip().split()),
            "top_k": top_k,
            "filters": filters or {},
            "include_restricted": include_restricted,
        }
        raw = json.dumps(payload, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if time.time() > expires_at:
                del self._store[key]
                return None
            return dict(value)

    def set(self, key: str, value: dict[str, Any]) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._store[key] = (time.time() + self.ttl_seconds, dict(value))

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._store)
