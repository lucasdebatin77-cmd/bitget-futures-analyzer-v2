"""Signal dataclass and strategy scoring rules."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.indicators import IndicatorSnapshot


@dataclass
class Signal:
    timestamp: str
    symbol: str
    side: str  # 'long' | 'short'
    confidence: float
    entry: float
    sl: float
    tp1: float
    tp2: float
    size: float
    leverage: int
    reason: str
    indicators: dict[str, float] = field(default_factory=dict)
    sentiment: float = 0.5
    whales: str = "neutral"
    backtest_winrate: str = "n/a"

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, default=str)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScoreResult:
    valid: bool
    score: float
    reason: str


def _score_long(
    h1: IndicatorSnapshot,
    m15: IndicatorSnapshot,
    sentiment: float,
    whales: str,
    min_confidence: float,
    rsi_oversold: int,
) -> ScoreResult:
    score = 0.0
    reasons = []

    if h1.rsi < rsi_oversold:
        score += 0.25
        reasons.append(f"RSI_H1={h1.rsi:.1f}<{rsi_oversold}")

    if m15.ema9 > m15.ema21:
        score += 0.20
        reasons.append("EMA9>EMA21 M15")

    if m15.volume > m15.volume_ma20 * 1.5:
        score += 0.15
        reasons.append("volume spike")

    if sentiment > 0.6:
        score += 0.15
        reasons.append(f"sentiment={sentiment:.2f}")

    if whales == "buying":
        score += 0.15
        reasons.append("whales buying")

    if h1.ema50 > h1.ema200:
        score += 0.10
        reasons.append("HTF uptrend")

    return ScoreResult(valid=score >= min_confidence, score=score, reason=" + ".join(reasons))


def _score_short(
    h1: IndicatorSnapshot,
    m15: IndicatorSnapshot,
    sentiment: float,
    whales: str,
    funding_high: bool,
    crowded_long: bool,
    min_confidence: float,
    rsi_overbought: int,
) -> ScoreResult:
    score = 0.0
    reasons = []

    if h1.rsi > rsi_overbought:
        score += 0.25
        reasons.append(f"RSI_H1={h1.rsi:.1f}>{rsi_overbought}")

    if m15.ema9 < m15.ema21:
        score += 0.20
        reasons.append("EMA9<EMA21 M15")

    if funding_high:
        score += 0.15
        reasons.append("funding high")

    if crowded_long:
        score += 0.15
        reasons.append("crowded long")

    if sentiment < 0.4:
        score += 0.15
        reasons.append(f"bearish sentiment={sentiment:.2f}")

    if whales == "selling":
        score += 0.10
        reasons.append("whales selling")
    elif h1.ema50 < h1.ema200:
        score += 0.10
        reasons.append("HTF downtrend")

    return ScoreResult(valid=score >= min_confidence, score=score, reason=" + ".join(reasons))


def evaluate(
    symbol: str,
    h1: IndicatorSnapshot,
    m15: IndicatorSnapshot,
    sentiment: float,
    whales: str,
    funding_high: bool,
    crowded_long: bool,
    equity: float,
    equity_percent: float,
    max_leverage: int,
    min_confidence: float,
    rsi_oversold: int,
    rsi_overbought: int,
    atr_multiplier_sl: float,
) -> Signal | None:
    """Evaluate long/short for a symbol; return a Signal or None."""
    long_r = _score_long(h1, m15, sentiment, whales, min_confidence, rsi_oversold)
    short_r = _score_short(
        h1, m15, sentiment, whales, funding_high, crowded_long,
        min_confidence, rsi_overbought,
    )

    price = m15.close
    if price <= 0 or h1.atr <= 0:
        return None

    if long_r.valid and long_r.score >= short_r.score:
        sl = price - h1.atr * atr_multiplier_sl
        tp1 = price * 1.015
        tp2 = price * 1.03
        size, lev = _size_and_leverage(price, sl, equity, equity_percent, max_leverage)
        if size <= 0:
            return None
        return _make_signal(symbol, "long", long_r, price, sl, tp1, tp2, size, lev, h1, m15, sentiment, whales)

    if short_r.valid:
        sl = price + h1.atr * atr_multiplier_sl
        tp1 = price * 0.985
        tp2 = price * 0.97
        size, lev = _size_and_leverage(price, sl, equity, equity_percent, max_leverage)
        if size <= 0:
            return None
        return _make_signal(symbol, "short", short_r, price, sl, tp1, tp2, size, lev, h1, m15, sentiment, whales)

    return None


def _size_and_leverage(
    price: float, sl: float, equity: float, equity_percent: float, max_leverage: int
) -> tuple[float, int]:
    risk_amount = equity * equity_percent
    risk_per_unit = abs(price - sl)
    if risk_per_unit <= 0 or price <= 0:
        return 0.0, 1
    size = risk_amount / risk_per_unit
    # Leverage scaled inversely to distance to SL, capped
    sl_pct = risk_per_unit / price
    leverage = max(1, min(max_leverage, int(0.5 / max(sl_pct, 0.001))))
    return float(size), int(leverage)


def _make_signal(
    symbol: str, side: str, score: ScoreResult,
    price: float, sl: float, tp1: float, tp2: float,
    size: float, leverage: int,
    h1: IndicatorSnapshot, m15: IndicatorSnapshot,
    sentiment: float, whales: str,
) -> Signal:
    return Signal(
        timestamp=datetime.now(UTC).isoformat(),
        symbol=symbol,
        side=side,
        confidence=round(score.score, 3),
        entry=round(price, 6),
        sl=round(sl, 6),
        tp1=round(tp1, 6),
        tp2=round(tp2, 6),
        size=round(size, 6),
        leverage=leverage,
        reason=score.reason,
        indicators={
            "rsi_h1": round(h1.rsi, 2),
            "ema9_m15": round(m15.ema9, 6),
            "ema21_m15": round(m15.ema21, 6),
            "atr_h1": round(h1.atr, 6),
        },
        sentiment=round(sentiment, 3),
        whales=whales,
    )
