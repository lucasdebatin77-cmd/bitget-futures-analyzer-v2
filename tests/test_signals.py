from src.indicators import IndicatorSnapshot
from src.signals import Signal, evaluate


def _snap(rsi=50.0, ema9=100.0, ema21=100.0, ema50=100.0, ema200=100.0,
          atr=2.0, vol=2000.0, vol_ma=1000.0, close=100.0) -> IndicatorSnapshot:
    return IndicatorSnapshot(
        ema9=ema9, ema21=ema21, ema50=ema50, ema200=ema200,
        rsi=rsi, macd=0.0, macd_signal=0.0, atr=atr,
        bb_upper=close + 2, bb_middle=close, bb_lower=close - 2,
        volume=vol, volume_ma20=vol_ma, close=close,
    )


def test_evaluate_long_high_confidence():
    h1 = _snap(rsi=30.0, ema50=110.0, ema200=100.0)
    m15 = _snap(rsi=35.0, ema9=102.0, ema21=100.0, vol=2000.0, vol_ma=1000.0)
    sig = evaluate(
        symbol="BTC/USDT:USDT", h1=h1, m15=m15,
        sentiment=0.8, whales="buying",
        funding_high=False, crowded_long=False,
        equity=10_000, equity_percent=0.01, max_leverage=20,
        min_confidence=0.82, rsi_oversold=35, rsi_overbought=65,
        atr_multiplier_sl=1.5,
    )
    assert isinstance(sig, Signal)
    assert sig.side == "long"
    assert sig.sl < sig.entry < sig.tp1 < sig.tp2
    assert sig.size > 0
    assert sig.leverage >= 1


def test_evaluate_short_high_confidence():
    h1 = _snap(rsi=72.0, ema50=90.0, ema200=100.0)
    m15 = _snap(ema9=98.0, ema21=100.0, vol=3000.0, vol_ma=1000.0)
    sig = evaluate(
        symbol="ETH/USDT:USDT", h1=h1, m15=m15,
        sentiment=0.25, whales="selling",
        funding_high=True, crowded_long=True,
        equity=10_000, equity_percent=0.01, max_leverage=20,
        min_confidence=0.82, rsi_oversold=35, rsi_overbought=65,
        atr_multiplier_sl=1.5,
    )
    assert sig is not None
    assert sig.side == "short"
    assert sig.sl > sig.entry > sig.tp1 > sig.tp2


def test_evaluate_returns_none_when_no_setup():
    h1 = _snap(rsi=50.0)
    m15 = _snap()
    sig = evaluate(
        symbol="X", h1=h1, m15=m15,
        sentiment=0.5, whales="neutral",
        funding_high=False, crowded_long=False,
        equity=10_000, equity_percent=0.01, max_leverage=20,
        min_confidence=0.82, rsi_oversold=35, rsi_overbought=65,
        atr_multiplier_sl=1.5,
    )
    assert sig is None


def test_evaluate_rejects_zero_atr():
    h1 = _snap(rsi=30.0, atr=0.0)
    m15 = _snap(ema9=102.0, ema21=100.0, vol=2000.0, vol_ma=1000.0)
    sig = evaluate(
        symbol="X", h1=h1, m15=m15,
        sentiment=0.8, whales="buying",
        funding_high=False, crowded_long=False,
        equity=10_000, equity_percent=0.01, max_leverage=20,
        min_confidence=0.82, rsi_oversold=35, rsi_overbought=65,
        atr_multiplier_sl=1.5,
    )
    assert sig is None
