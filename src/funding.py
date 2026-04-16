"""Funding rate and long/short ratio fetch. Replaces previous random placeholders."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.logging_setup import get_logger

logger = get_logger(__name__)


@dataclass
class MarketBias:
    funding_rate: float
    long_short_ratio: float

    @property
    def funding_high(self) -> bool:
        return self.funding_rate > 0.0002  # 0.02% per 8h threshold

    @property
    def crowded_long(self) -> bool:
        return self.long_short_ratio > 1.85  # > 65% long bias


async def fetch_market_bias(exchange: Any, symbol: str) -> MarketBias:
    funding = 0.0
    ratio = 1.0
    try:
        fr = await exchange.fetch_funding_rate(symbol)
        funding = float(fr.get("fundingRate", 0) or 0)
    except Exception as e:
        logger.debug("funding_unavailable", symbol=symbol, error=str(e))

    # Bitget exposes long/short ratio via fetchOpenInterest / proprietary endpoints; best-effort only.
    try:
        oi = await exchange.fetch_open_interest(symbol) if hasattr(exchange, "fetch_open_interest") else None
        if oi and isinstance(oi.get("info"), dict):
            info = oi["info"]
            long_amt = float(info.get("longAmount", info.get("long", 0)) or 0)
            short_amt = float(info.get("shortAmount", info.get("short", 0)) or 0)
            if short_amt > 0:
                ratio = long_amt / short_amt
    except Exception as e:
        logger.debug("oi_unavailable", symbol=symbol, error=str(e))

    return MarketBias(funding_rate=funding, long_short_ratio=ratio)
