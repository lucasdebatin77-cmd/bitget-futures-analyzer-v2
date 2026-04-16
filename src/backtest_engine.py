"""Backtest engine v2.1 — vectorized, realistic fill logic, proper PF."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import ccxt
import numpy as np
import pandas as pd

from src.config import LoggingConfig
from src.indicators import atr as atr_series
from src.indicators import ema as ema_series
from src.indicators import rsi as rsi_series
from src.logging_setup import get_logger, setup_logging

logger = get_logger("backtest")

DEFAULT_SYMBOLS = [
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
    "SOL/USDT:USDT",
    "BNB/USDT:USDT",
    "AVAX/USDT:USDT",
]


@dataclass
class Trade:
    symbol: str
    side: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    size: float
    leverage: int
    opened_at: pd.Timestamp
    closed_at: pd.Timestamp | None = None
    exit: float | None = None
    pnl: float = 0.0
    reason: str = ""


@dataclass
class BacktestResult:
    days: int
    trades: int
    win_rate: float
    profit_factor: float
    total_return_pct: float
    max_drawdown_pct: float
    sharpe: float
    final_equity: float
    params: dict[str, float] = field(default_factory=dict)
    trade_log: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "days": self.days,
            "trades": self.trades,
            "win_rate": self.win_rate,
            "profit_factor": self.profit_factor,
            "total_return_pct": self.total_return_pct,
            "max_drawdown_pct": self.max_drawdown_pct,
            "sharpe": self.sharpe,
            "final_equity": self.final_equity,
            "params": self.params,
        }


class BacktestEngine:
    def __init__(self, symbols: list[str] | None = None):
        self.exchange = ccxt.bitget({"enableRateLimit": True})
        self.symbols = symbols or DEFAULT_SYMBOLS

    def fetch_data(self, days: int = 30) -> dict[str, dict[str, pd.DataFrame]]:
        logger.info("backtest_fetch_start", days=days, symbols=self.symbols)
        since = int((datetime.now(UTC) - timedelta(days=days)).timestamp() * 1000)
        data: dict[str, dict[str, pd.DataFrame]] = {}

        for sym in self.symbols:
            d: dict[str, pd.DataFrame] = {}
            for tf, lim in (("1h", 800), ("15m", 2000)):
                try:
                    ohlcv = self.exchange.fetch_ohlcv(sym, tf, since=since, limit=lim)
                except (ccxt.NetworkError, ccxt.ExchangeError) as e:
                    logger.warning("fetch_failed", symbol=sym, timeframe=tf, error=str(e))
                    continue
                if not ohlcv:
                    continue
                df = pd.DataFrame(ohlcv, columns=["ts", "open", "high", "low", "close", "volume"])
                df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
                df.set_index("ts", inplace=True)
                d[tf] = df
                time.sleep(0.15)
            if d:
                data[sym] = d
            time.sleep(0.25)

        logger.info("backtest_fetch_done", ok=len(data))
        return data

    @staticmethod
    def _precompute(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["ema9"] = ema_series(out["close"], 9)
        out["ema21"] = ema_series(out["close"], 21)
        out["ema50"] = ema_series(out["close"], 50)
        out["ema200"] = ema_series(out["close"], 200)
        out["rsi"] = rsi_series(out["close"], 14)
        out["atr"] = atr_series(out, 14)
        out["vol_ma"] = out["volume"].rolling(20, min_periods=20).mean()
        return out

    def run(
        self,
        days: int = 30,
        rsi_os: int = 35,
        rsi_ob: int = 65,
        vol_mult: float = 1.5,
        atr_sl_mult: float = 1.5,
        risk_pct: float = 0.01,
        max_positions: int = 3,
        max_leverage: int = 20,
        data: dict[str, dict[str, pd.DataFrame]] | None = None,
    ) -> BacktestResult:
        if data is None:
            data = self.fetch_data(days)
        if not data:
            logger.warning("backtest_no_data")
            return BacktestResult(days=days, trades=0, win_rate=0, profit_factor=0,
                                  total_return_pct=0, max_drawdown_pct=0, sharpe=0,
                                  final_equity=0)

        # Precompute indicators once per symbol/timeframe
        prepared: dict[str, dict[str, pd.DataFrame]] = {
            sym: {tf: self._precompute(df) for tf, df in tfs.items()}
            for sym, tfs in data.items()
        }

        equity = 10_000.0
        initial = equity
        trades: list[Trade] = []
        open_positions: dict[str, Trade] = {}
        equity_curve: list[float] = [equity]

        all_ts: set[pd.Timestamp] = set()
        for d in prepared.values():
            if "15m" in d:
                all_ts.update(d["15m"].index)
        timeline = sorted(all_ts)

        for ts in timeline:
            # 1) Close open positions using the *current* candle (realistic: first candle where SL/TP hit)
            for sym in list(open_positions.keys()):
                df15 = prepared.get(sym, {}).get("15m")
                if df15 is None or ts not in df15.index:
                    continue
                candle = df15.loc[ts]
                t = open_positions[sym]
                hit_sl = (t.side == "long" and candle["low"] <= t.sl) or (
                    t.side == "short" and candle["high"] >= t.sl
                )
                hit_tp = (t.side == "long" and candle["high"] >= t.tp2) or (
                    t.side == "short" and candle["low"] <= t.tp2
                )
                # Conservative: if both SL and TP hit in same candle, assume SL first
                if hit_sl:
                    exit_price = t.sl
                    reason = "SL"
                elif hit_tp:
                    exit_price = t.tp2
                    reason = "TP2"
                else:
                    continue

                direction = 1 if t.side == "long" else -1
                pnl = (exit_price - t.entry) * direction * t.size
                t.exit = exit_price
                t.closed_at = ts
                t.pnl = pnl
                t.reason = reason
                trades.append(t)
                equity += pnl
                equity_curve.append(equity)
                del open_positions[sym]

            # 2) Open new positions (respect max_positions)
            if len(open_positions) >= max_positions:
                continue

            for sym, tfs in prepared.items():
                if sym in open_positions:
                    continue
                df15 = tfs.get("15m")
                df1h = tfs.get("1h")
                if df15 is None or df1h is None or ts not in df15.index:
                    continue

                # Latest 1h candle at-or-before ts
                ts_aligned = df1h.index.asof(ts)
                if pd.isna(ts_aligned):
                    continue

                row15 = df15.loc[ts]
                row1h = df1h.loc[ts_aligned]

                if any(pd.isna(row15[c]) for c in ("ema9", "ema21", "vol_ma")):
                    continue
                if any(pd.isna(row1h[c]) for c in ("rsi", "atr", "ema50", "ema200")):
                    continue

                price = float(row15["close"])
                rsi_h1 = float(row1h["rsi"])
                atr_h1 = float(row1h["atr"])
                if atr_h1 <= 0 or price <= 0:
                    continue

                ema9_m15 = float(row15["ema9"])
                ema21_m15 = float(row15["ema21"])
                vol = float(row15["volume"])
                vol_ma = float(row15["vol_ma"])
                htf_up = row1h["ema50"] > row1h["ema200"]
                htf_dn = row1h["ema50"] < row1h["ema200"]

                side = None
                if rsi_h1 < rsi_os and ema9_m15 > ema21_m15 and vol > vol_mult * vol_ma and htf_up:
                    side = "long"
                elif rsi_h1 > rsi_ob and ema9_m15 < ema21_m15 and vol > vol_mult * vol_ma and htf_dn:
                    side = "short"
                if side is None:
                    continue

                if side == "long":
                    sl = price - atr_h1 * atr_sl_mult
                    tp1 = price * 1.015
                    tp2 = price * 1.030
                else:
                    sl = price + atr_h1 * atr_sl_mult
                    tp1 = price * 0.985
                    tp2 = price * 0.970

                risk_amount = equity * risk_pct
                risk_per_unit = abs(price - sl)
                if risk_per_unit <= 0:
                    continue
                size = risk_amount / risk_per_unit
                sl_pct = risk_per_unit / price
                leverage = max(1, min(max_leverage, int(0.5 / max(sl_pct, 0.001))))

                open_positions[sym] = Trade(
                    symbol=sym,
                    side=side,
                    entry=price,
                    sl=sl,
                    tp1=tp1,
                    tp2=tp2,
                    size=size,
                    leverage=leverage,
                    opened_at=ts,
                )

        # Metrics
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]
        win_rate = (len(wins) / len(trades) * 100) if trades else 0.0
        gross_win = sum(t.pnl for t in wins)
        gross_loss = abs(sum(t.pnl for t in losses))
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)
        total_return_pct = (equity - initial) / initial * 100

        curve = np.array(equity_curve, dtype=float)
        peaks = np.maximum.accumulate(curve)
        drawdowns = (peaks - curve) / peaks
        max_dd_pct = float(np.max(drawdowns) * 100) if len(drawdowns) else 0.0

        returns = np.diff(curve) / curve[:-1] if len(curve) > 1 else np.array([0.0])
        sharpe = float(np.mean(returns) / np.std(returns) * np.sqrt(252)) if np.std(returns) > 0 else 0.0

        return BacktestResult(
            days=days,
            trades=len(trades),
            win_rate=round(win_rate, 2),
            profit_factor=round(profit_factor, 3) if profit_factor != float("inf") else 999.0,
            total_return_pct=round(total_return_pct, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            sharpe=round(sharpe, 3),
            final_equity=round(equity, 2),
            params={
                "rsi_os": rsi_os, "rsi_ob": rsi_ob, "vol_mult": vol_mult,
                "atr_sl_mult": atr_sl_mult, "risk_pct": risk_pct,
            },
            trade_log=[
                {
                    "symbol": t.symbol, "side": t.side, "pnl": t.pnl,
                    "opened_at": str(t.opened_at), "closed_at": str(t.closed_at),
                    "reason": t.reason, "entry": t.entry, "exit": t.exit,
                }
                for t in trades
            ],
        )

    def optimize(self, days: int = 30) -> BacktestResult:
        logger.info("optimization_start", days=days)
        data = self.fetch_data(days)
        best: BacktestResult | None = None
        best_score = -float("inf")

        for rsi_os in (30, 35, 40):
            for rsi_ob in (60, 65, 70):
                for vol in (1.2, 1.5, 2.0):
                    res = self.run(days=days, rsi_os=rsi_os, rsi_ob=rsi_ob,
                                   vol_mult=vol, data=data)
                    # Score: Sharpe-adjusted return, requires min trades
                    score = res.sharpe if res.trades >= 5 else -1.0
                    if score > best_score:
                        best_score = score
                        best = res
                    logger.info(
                        "opt_iteration",
                        rsi_os=rsi_os, rsi_ob=rsi_ob, vol=vol,
                        trades=res.trades, win_rate=res.win_rate,
                        pf=res.profit_factor, sharpe=res.sharpe,
                    )

        if best is None:
            logger.warning("optimization_no_viable_params")
            return self.run(days=days, data=data)
        logger.info("optimization_best", params=best.params, sharpe=best.sharpe)
        return best


def main() -> None:
    setup_logging(LoggingConfig())
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--optimize", action="store_true")
    args = parser.parse_args()

    bt = BacktestEngine()
    result = bt.optimize(args.days) if args.optimize else bt.run(args.days)
    print(json.dumps(result.to_dict(), indent=2, default=str))


if __name__ == "__main__":
    main()
