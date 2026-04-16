"""Whale activity derived from order book imbalance and recent large trades.

Uses the exchange client passed by the caller. No randomness.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from src.logging_setup import get_logger

logger = get_logger(__name__)

WhaleState = Literal["buying", "selling", "neutral"]


@dataclass
class WhaleReading:
    state: WhaleState
    bid_ask_ratio: float
    large_buy_volume: float
    large_sell_volume: float


class WhaleTracker:
    """Estimates whale bias from L2 order book + recent trades."""

    def __init__(self, exchange: Any, large_trade_usd: float = 100_000.0, depth_levels: int = 20):
        self.exchange = exchange
        self.large_trade_usd = large_trade_usd
        self.depth_levels = depth_levels

    async def read(self, symbol: str) -> WhaleReading:
        try:
            book = await self.exchange.fetch_order_book(symbol, limit=self.depth_levels)
            bid_vol = sum(size for _, size in (book.get("bids") or [])[: self.depth_levels])
            ask_vol = sum(size for _, size in (book.get("asks") or [])[: self.depth_levels])
            ratio = (bid_vol / ask_vol) if ask_vol > 0 else 1.0
        except Exception as e:  # network / exchange issues
            logger.warning("whale_orderbook_failed", symbol=symbol, error=str(e))
            ratio = 1.0

        large_buy = 0.0
        large_sell = 0.0
        try:
            trades = await self.exchange.fetch_trades(symbol, limit=200)
            for t in trades:
                usd = float(t.get("amount", 0)) * float(t.get("price", 0))
                if usd < self.large_trade_usd:
                    continue
                if (t.get("side") or "").lower() == "buy":
                    large_buy += usd
                else:
                    large_sell += usd
        except Exception as e:
            logger.warning("whale_trades_failed", symbol=symbol, error=str(e))

        state: WhaleState = "neutral"
        if ratio > 1.15 or (large_buy > 0 and large_buy > 1.25 * large_sell):
            state = "buying"
        elif ratio < 0.85 or (large_sell > 0 and large_sell > 1.25 * large_buy):
            state = "selling"

        return WhaleReading(
            state=state,
            bid_ask_ratio=round(ratio, 3),
            large_buy_volume=round(large_buy, 2),
            large_sell_volume=round(large_sell, 2),
        )
