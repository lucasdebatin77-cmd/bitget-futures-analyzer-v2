"""Async circuit breaker for flaky external APIs."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from src.logging_setup import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    """Simple closed/open/half-open breaker with a single reset timeout."""

    def __init__(self, failure_threshold: int = 5, reset_timeout: float = 60.0, name: str = "cb"):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.name = name
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = asyncio.Lock()

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        if time.monotonic() - self._opened_at >= self.reset_timeout:
            return "half-open"
        return "open"

    async def call(self, func: Callable[..., Awaitable[T]], *args, **kwargs) -> T:
        async with self._lock:
            state = self.state
            if state == "open":
                raise CircuitOpenError(f"circuit '{self.name}' open")
        try:
            result = await func(*args, **kwargs)
        except Exception:
            async with self._lock:
                self._failures += 1
                if self._failures >= self.failure_threshold:
                    self._opened_at = time.monotonic()
                    logger.warning("circuit_opened", name=self.name, failures=self._failures)
            raise
        else:
            async with self._lock:
                if self._opened_at is not None:
                    logger.info("circuit_closed", name=self.name)
                self._failures = 0
                self._opened_at = None
            return result
