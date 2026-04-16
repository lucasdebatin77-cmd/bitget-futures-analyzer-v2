import numpy as np
import pandas as pd

from src.backtest_engine import BacktestEngine


def _synthetic_pair(seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    n = 500
    idx15 = pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC")
    idx1h = pd.date_range("2024-01-01", periods=n // 4, freq="h", tz="UTC")

    def make(idx, scale=1.0):
        noise = rng.normal(0, 1, len(idx)).cumsum() * scale
        price = 100 + noise
        df = pd.DataFrame({
            "open": price,
            "high": price + rng.uniform(0.5, 1.5, len(idx)),
            "low": price - rng.uniform(0.5, 1.5, len(idx)),
            "close": price,
            "volume": rng.uniform(1000, 5000, len(idx)),
        }, index=idx)
        df.index.name = "ts"
        return df

    return {"15m": make(idx15, 0.5), "1h": make(idx1h, 1.0)}


def test_backtest_run_produces_result_dict():
    bt = BacktestEngine(symbols=["FAKE"])
    data = {"FAKE": _synthetic_pair(seed=42)}
    result = bt.run(days=7, data=data)
    d = result.to_dict()
    assert {"days", "trades", "win_rate", "profit_factor",
            "total_return_pct", "max_drawdown_pct", "sharpe",
            "final_equity", "params"} <= d.keys()
    assert d["days"] == 7


def test_backtest_empty_data_returns_zero_result():
    bt = BacktestEngine(symbols=["FAKE"])
    result = bt.run(days=7, data={})
    assert result.trades == 0
    assert result.win_rate == 0


def test_precompute_adds_indicator_columns():
    df = _synthetic_pair()["15m"]
    out = BacktestEngine._precompute(df)
    for c in ("ema9", "ema21", "ema50", "ema200", "rsi", "atr", "vol_ma"):
        assert c in out.columns
