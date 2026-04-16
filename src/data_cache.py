"""In-memory OHLCV cache with TTL."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass


@dataclass
class CacheEntry:
    data: list[list]
    expires_at: float


class OHLCVCache:
    def __init__(self, ttl_seconds: int = 60):
        self.ttl = ttl_seconds
        self._store: dict[tuple[str, str, int], CacheEntry] = {}
        self._lock = asyncio.Lock()

    async def get(self, symbol: str, timeframe: str, limit: int) -> list[list] | None:
        key = (symbol, timeframe, limit)
        async with self._lock:
            entry = self._store.get(key)
            if entry and entry.expires_at > time.monotonic():
                return entry.data
            return None

    async def set(self, symbol: str, timeframe: str, limit: int, data: list[list]) -> None:
        key = (symbol, timeframe, limit)
        async with self._lock:
            self._store[key] = CacheEntry(data=data, expires_at=time.monotonic() + self.ttl)

    async def clear(self) -> None:
        async with self._lock:
            self._store.clear()
