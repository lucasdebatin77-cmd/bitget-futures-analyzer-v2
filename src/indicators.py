"""Pure-function technical indicators. Vectorized and NaN-safe."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class IndicatorSnapshot:
    ema9: float
    ema21: float
    ema50: float
    ema200: float
    rsi: float
    macd: float
    macd_signal: float
    atr: float
    bb_upper: float
    bb_middle: float
    bb_lower: float
    volume: float
    volume_ma20: float
    close: float

    def is_complete(self) -> bool:
        """Return False if any required indicator is NaN."""
        for v in (self.ema9, self.ema21, self.ema50, self.rsi, self.atr):
            if v is None or (isinstance(v, float) and np.isnan(v)):
                return False
        return True


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0).rolling(window=period, min_periods=period).mean()
    loss = (-delta.where(delta < 0, 0.0)).rolling(window=period, min_periods=period).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # When loss==0 and gain>0 -> RSI ~100; when both zero -> NaN (safer than inf)
    out = out.fillna(50.0)
    return out


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(window=period, min_periods=period).mean()


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[pd.Series, pd.Series]:
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return macd_line, signal_line


def bollinger(series: pd.Series, period: int = 20, std_mult: float = 2.0) -> tuple[pd.Series, pd.Series, pd.Series]:
    mid = series.rolling(window=period, min_periods=period).mean()
    std = series.rolling(window=period, min_periods=period).std()
    upper = mid + std_mult * std
    lower = mid - std_mult * std
    return upper, mid, lower


def compute_all(df: pd.DataFrame) -> IndicatorSnapshot | None:
    """Compute indicators and return the last-row snapshot. Returns None if insufficient data."""
    if df is None or df.empty or len(df) < 50:
        return None

    close = df["close"]

    ema9 = ema(close, 9).iloc[-1]
    ema21 = ema(close, 21).iloc[-1]
    ema50 = ema(close, 50).iloc[-1] if len(df) >= 50 else np.nan
    ema200 = ema(close, 200).iloc[-1] if len(df) >= 200 else np.nan
    rsi_val = rsi(close, 14).iloc[-1]
    macd_line, macd_sig = macd(close)
    atr_val = atr(df, 14).iloc[-1]
    bb_u, bb_m, bb_l = bollinger(close)

    vol = float(df["volume"].iloc[-1])
    vol_ma = float(df["volume"].rolling(20, min_periods=20).mean().iloc[-1]) if len(df) >= 20 else np.nan

    return IndicatorSnapshot(
        ema9=float(ema9),
        ema21=float(ema21),
        ema50=float(ema50) if not np.isnan(ema50) else float(ema21),
        ema200=float(ema200) if not np.isnan(ema200) else float(ema50) if not np.isnan(ema50) else float(ema21),
        rsi=float(rsi_val) if not np.isnan(rsi_val) else 50.0,
        macd=float(macd_line.iloc[-1]) if not np.isnan(macd_line.iloc[-1]) else 0.0,
        macd_signal=float(macd_sig.iloc[-1]) if not np.isnan(macd_sig.iloc[-1]) else 0.0,
        atr=float(atr_val) if not np.isnan(atr_val) else 0.0,
        bb_upper=float(bb_u.iloc[-1]) if not np.isnan(bb_u.iloc[-1]) else float(close.iloc[-1]),
        bb_middle=float(bb_m.iloc[-1]) if not np.isnan(bb_m.iloc[-1]) else float(close.iloc[-1]),
        bb_lower=float(bb_l.iloc[-1]) if not np.isnan(bb_l.iloc[-1]) else float(close.iloc[-1]),
        volume=vol,
        volume_ma20=vol_ma if not np.isnan(vol_ma) else vol,
        close=float(close.iloc[-1]),
    )
