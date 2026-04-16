"""Sentiment sources: Fear & Greed Index + optional Twitter.

No randomness: when sources are unavailable we return a neutral 0.5 with a
reason string. Callers can treat the failure as neutral or skip the signal.
"""

from __future__ import annotations

from dataclasses import dataclass

import aiohttp

from src.logging_setup import get_logger

logger = get_logger(__name__)


@dataclass
class SentimentReading:
    score: float  # 0..1
    source: str
    raw: dict | None = None


class SentimentProvider:
    """Aggregate sentiment. Score is clamped to [0, 1]."""

    FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=1"

    def __init__(self, twitter_bearer: str = "", fear_greed_enabled: bool = True, timeout: float = 5.0):
        self.twitter_bearer = twitter_bearer
        self.fear_greed_enabled = fear_greed_enabled
        self.timeout = timeout
        self._last_fng: SentimentReading | None = None

    async def fear_greed(self) -> SentimentReading | None:
        if not self.fear_greed_enabled:
            return None
        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with (
                aiohttp.ClientSession(timeout=timeout) as session,
                session.get(self.FEAR_GREED_URL) as resp,
            ):
                if resp.status != 200:
                    logger.warning("fng_http_error", status=resp.status)
                    return None
                payload = await resp.json()
                data = (payload.get("data") or [{}])[0]
                value = int(data.get("value", 50))
                reading = SentimentReading(score=value / 100.0, source="fear_greed", raw=data)
                self._last_fng = reading
                return reading
        except (TimeoutError, aiohttp.ClientError, ValueError) as e:
            logger.warning("fng_fetch_failed", error=str(e))
            return self._last_fng  # last-known is better than neutral

    async def get(self, symbol: str) -> SentimentReading:
        """Return blended sentiment for a symbol. Symbol ignored for F&G (market-wide)."""
        readings = []
        fng = await self.fear_greed()
        if fng is not None:
            readings.append(fng)

        if not readings:
            return SentimentReading(score=0.5, source="neutral_fallback")

        avg = sum(r.score for r in readings) / len(readings)
        return SentimentReading(
            score=max(0.0, min(1.0, avg)),
            source="+".join(r.source for r in readings),
        )
