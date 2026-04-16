"""Shared fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _make_ohlcv(n: int = 250, trend: float = 0.0, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 1, n).cumsum()
    prices = 100 + noise + np.linspace(0, trend, n)
    high = prices + rng.uniform(0.5, 2, n)
    low = prices - rng.uniform(0.5, 2, n)
    vol = rng.uniform(1000, 5000, n)
    return pd.DataFrame({
        "timestamp": pd.date_range("2024-01-01", periods=n, freq="h", tz="UTC"),
        "open": prices,
        "high": high,
        "low": low,
        "close": prices,
        "volume": vol,
    })


@pytest.fixture
def sample_ohlcv() -> pd.DataFrame:
    return _make_ohlcv()


@pytest.fixture
def trending_up_ohlcv() -> pd.DataFrame:
    return _make_ohlcv(n=250, trend=30, seed=1)


@pytest.fixture
def trending_down_ohlcv() -> pd.DataFrame:
    return _make_ohlcv(n=250, trend=-30, seed=2)
