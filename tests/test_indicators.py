import math

import pandas as pd

from src.indicators import atr, bollinger, compute_all, ema, rsi


def test_ema_monotone_on_increasing_series():
    s = pd.Series(range(100), dtype=float)
    result = ema(s, 10)
    assert result.iloc[-1] > result.iloc[0]
    assert not math.isnan(result.iloc[-1])


def test_rsi_bounds(sample_ohlcv):
    r = rsi(sample_ohlcv["close"], 14).dropna()
    assert (r >= 0).all() and (r <= 100).all()


def test_rsi_handles_flat_series():
    s = pd.Series([100.0] * 50)
    r = rsi(s, 14)
    # All gains and losses are zero → neutral 50 fallback
    assert r.iloc[-1] == 50.0


def test_atr_positive(sample_ohlcv):
    a = atr(sample_ohlcv, 14).dropna()
    assert (a >= 0).all()


def test_bollinger_ordering(sample_ohlcv):
    upper, middle, lower = bollinger(sample_ohlcv["close"], 20, 2.0)
    df = pd.concat([upper, middle, lower], axis=1).dropna()
    assert (df.iloc[:, 0] >= df.iloc[:, 1]).all()
    assert (df.iloc[:, 1] >= df.iloc[:, 2]).all()


def test_compute_all_returns_none_for_short_df():
    short = pd.DataFrame({c: [1.0] * 10 for c in ["open", "high", "low", "close", "volume"]})
    assert compute_all(short) is None


def test_compute_all_snapshot_complete(sample_ohlcv):
    snap = compute_all(sample_ohlcv)
    assert snap is not None
    assert snap.is_complete()
    assert snap.close > 0
    assert 0 <= snap.rsi <= 100
