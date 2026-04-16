import asyncio

import pytest

from src.data_cache import OHLCVCache


@pytest.mark.asyncio
async def test_cache_hit_and_miss():
    cache = OHLCVCache(ttl_seconds=60)
    assert await cache.get("BTC", "1h", 100) is None
    data = [[1, 2, 3, 4, 5, 6]]
    await cache.set("BTC", "1h", 100, data)
    assert await cache.get("BTC", "1h", 100) == data
    # Different key is a miss
    assert await cache.get("BTC", "1h", 50) is None


@pytest.mark.asyncio
async def test_cache_ttl_expires():
    cache = OHLCVCache(ttl_seconds=0)
    await cache.set("X", "1m", 10, [[1]])
    await asyncio.sleep(0.01)
    assert await cache.get("X", "1m", 10) is None


@pytest.mark.asyncio
async def test_cache_clear():
    cache = OHLCVCache(ttl_seconds=60)
    await cache.set("X", "1m", 10, [[1]])
    await cache.clear()
    assert await cache.get("X", "1m", 10) is None
