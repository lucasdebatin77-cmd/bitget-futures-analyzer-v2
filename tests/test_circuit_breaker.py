import asyncio

import pytest

from src.circuit_breaker import CircuitBreaker, CircuitOpenError


@pytest.mark.asyncio
async def test_breaker_opens_after_threshold():
    cb = CircuitBreaker(failure_threshold=2, reset_timeout=60, name="t")

    async def fail():
        raise RuntimeError("boom")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await cb.call(fail)

    assert cb.state == "open"
    with pytest.raises(CircuitOpenError):
        await cb.call(fail)


@pytest.mark.asyncio
async def test_breaker_resets_after_timeout():
    cb = CircuitBreaker(failure_threshold=1, reset_timeout=0.05, name="t")

    async def fail():
        raise RuntimeError("boom")

    async def ok():
        return "ok"

    with pytest.raises(RuntimeError):
        await cb.call(fail)
    assert cb.state == "open"
    await asyncio.sleep(0.06)
    # In half-open it allows a trial call; success resets to closed.
    assert await cb.call(ok) == "ok"
    assert cb.state == "closed"
