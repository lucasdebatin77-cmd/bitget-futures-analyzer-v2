"""BitgetFuturesAnalyzer v2.1 - orchestrates analysis loop.

Improvements over v2.0:
- Env-var expansion + Pydantic config validation
- Auto-creates logs/signals/data dirs
- Real sentiment (Fear & Greed), whale tracker (order book + trades), funding/OI bias
- Live equity sync from exchange balance
- Parallel per-symbol analysis (asyncio.gather)
- OHLCV cache, circuit breaker, retry/backoff
- SQLite persistence + Flask API for dashboard
- Prometheus metrics, structured logging
- Graceful shutdown on SIGINT/SIGTERM
"""

from __future__ import annotations

import asyncio
import contextlib
import signal as signal_module
import threading
import time
from pathlib import Path

import ccxt.pro as ccxt_pro
import pandas as pd
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src import metrics
from src.api import create_app
from src.circuit_breaker import CircuitBreaker, CircuitOpenError
from src.config import AppConfig, load_config
from src.data_cache import OHLCVCache
from src.database import SignalDatabase
from src.funding import fetch_market_bias
from src.indicators import compute_all
from src.logging_setup import get_logger, setup_logging
from src.sentiment import SentimentProvider
from src.signals import Signal, evaluate
from src.telegram_notifier import TelegramNotifier
from src.whale_tracker import WhaleTracker

logger = get_logger("analyzer")


class BitgetFuturesAnalyzer:
    def __init__(self, config: AppConfig):
        self.config = config
        self._ensure_directories()

        self.exchange = ccxt_pro.bitget({
            "apiKey": config.bitget.api_key,
            "secret": config.bitget.api_secret,
            "password": config.bitget.passphrase,
            "enableRateLimit": True,
            "options": {"defaultType": "swap"},
        })
        if config.bitget.sandbox:
            self.exchange.set_sandbox_mode(True)

        self.db = SignalDatabase(config.database.path)
        self.cache = OHLCVCache(ttl_seconds=config.cache.ohlcv_ttl_seconds)
        self.sentiment_provider = SentimentProvider(
            twitter_bearer=config.sentiment.twitter_bearer,
            fear_greed_enabled=config.sentiment.fear_greed_enabled,
        )
        self.whale_tracker = WhaleTracker(self.exchange)
        self.notifier = TelegramNotifier(
            token=config.alert.telegram_token,
            chat_id=config.alert.chat_id,
            webhook_url=config.alert.webhook_url,
            retries=config.alert.retries,
        )

        cb_cfg = config.circuit_breaker
        self.exchange_breaker = CircuitBreaker(
            failure_threshold=cb_cfg.failure_threshold,
            reset_timeout=cb_cfg.reset_timeout_seconds,
            name="bitget_exchange",
        )

        self.equity: float = self.db.latest_equity() or 10_000.0
        self._stop_event = asyncio.Event()
        self._open_symbols: set[str] = {s["symbol"] for s in self.db.list_open()}

    def _ensure_directories(self) -> None:
        for d in ("logs", "signals", "data", "dashboard"):
            Path(d).mkdir(parents=True, exist_ok=True)

    # ---------- Data fetching ----------
    async def _fetch_ohlcv(self, symbol: str, timeframe: str, limit: int) -> list[list]:
        cached = await self.cache.get(symbol, timeframe, limit)
        if cached is not None:
            return cached

        async def _do_fetch():
            return await self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential(min=1, max=6),
            retry=retry_if_exception_type(Exception),
            reraise=True,
        ):
            with attempt:
                data = await self.exchange_breaker.call(_do_fetch)
        await self.cache.set(symbol, timeframe, limit, data)
        return data

    async def _sync_equity(self) -> None:
        if not self.config.bitget.api_key:
            return
        try:
            balance = await self.exchange.fetch_balance()
            usdt = balance.get("total", {}).get("USDT")
            if usdt:
                self.equity = float(usdt)
                self.db.record_equity(pd.Timestamp.utcnow().isoformat(), self.equity)
                metrics.current_equity.set(self.equity)
                logger.info("equity_synced", equity=self.equity)
        except Exception as e:
            logger.warning("equity_sync_failed", error=str(e))

    # ---------- Analysis ----------
    async def analyze_symbol(self, symbol: str) -> Signal | None:
        if symbol in self._open_symbols:
            logger.debug("skip_symbol_has_open_position", symbol=symbol)
            metrics.analyses_total.labels(symbol=symbol, outcome="skip_open").inc()
            return None

        start = time.monotonic()
        try:
            ohlcv_h1 = await self._fetch_ohlcv(symbol, "1h", 250)
            ohlcv_m15 = await self._fetch_ohlcv(symbol, "15m", 120)
        except CircuitOpenError:
            metrics.analyses_total.labels(symbol=symbol, outcome="circuit_open").inc()
            return None
        except (RetryError, Exception) as e:
            logger.error("ohlcv_fetch_failed", symbol=symbol, error=str(e))
            metrics.analyses_total.labels(symbol=symbol, outcome="fetch_error").inc()
            return None

        if not ohlcv_h1 or not ohlcv_m15 or len(ohlcv_h1) < 50 or len(ohlcv_m15) < 30:
            metrics.analyses_total.labels(symbol=symbol, outcome="insufficient_data").inc()
            return None

        cols = ["timestamp", "open", "high", "low", "close", "volume"]
        df_h1 = pd.DataFrame(ohlcv_h1, columns=cols)
        df_m15 = pd.DataFrame(ohlcv_m15, columns=cols)

        h1_snap = compute_all(df_h1)
        m15_snap = compute_all(df_m15)
        if h1_snap is None or m15_snap is None or not h1_snap.is_complete() or not m15_snap.is_complete():
            metrics.analyses_total.labels(symbol=symbol, outcome="indicator_nan").inc()
            return None

        sentiment_reading, bias = await asyncio.gather(
            self.sentiment_provider.get(symbol),
            fetch_market_bias(self.exchange, symbol),
            return_exceptions=False,
        )
        try:
            whale_reading = await self.whale_tracker.read(symbol)
        except Exception as e:
            logger.warning("whale_read_failed", symbol=symbol, error=str(e))
            whale_reading = None

        whale_state = whale_reading.state if whale_reading else "neutral"

        signal = evaluate(
            symbol=symbol,
            h1=h1_snap,
            m15=m15_snap,
            sentiment=sentiment_reading.score,
            whales=whale_state,
            funding_high=bias.funding_high,
            crowded_long=bias.crowded_long,
            equity=self.equity,
            equity_percent=self.config.risk.equity_percent,
            max_leverage=self.config.risk.max_leverage,
            min_confidence=self.config.analysis.min_confidence,
            rsi_oversold=self.config.indicators.rsi_oversold,
            rsi_overbought=self.config.indicators.rsi_overbought,
            atr_multiplier_sl=self.config.indicators.atr_multiplier_sl,
        )

        metrics.analysis_duration.observe(time.monotonic() - start)
        outcome = "signal" if signal else "no_signal"
        metrics.analyses_total.labels(symbol=symbol, outcome=outcome).inc()
        return signal

    # ---------- Loop ----------
    async def _process_signal(self, signal: Signal) -> None:
        try:
            signal_id = self.db.insert_signal(signal)
            self._open_symbols.add(signal.symbol)
            metrics.signals_generated.labels(symbol=signal.symbol, side=signal.side).inc()
            metrics.open_positions.set(len(self._open_symbols))
            logger.info(
                "signal_generated",
                id=signal_id,
                symbol=signal.symbol,
                side=signal.side,
                confidence=signal.confidence,
            )

            # Save JSON snapshot (best-effort; DB is the source of truth)
            try:
                Path("signals").mkdir(exist_ok=True)
                ts = signal.timestamp.replace(":", "").replace("-", "")
                snap = Path("signals") / f"signal_{signal.symbol.replace('/', '_').replace(':', '_')}_{ts}.json"
                snap.write_text(signal.to_json(), encoding="utf-8")
            except OSError as e:
                logger.warning("signal_snapshot_failed", error=str(e))

            ok = await self.notifier.send(signal)
            if not ok:
                metrics.telegram_errors.inc()
        except Exception as e:
            logger.error("process_signal_failed", error=str(e))

    async def _run_one_cycle(self) -> None:
        cycle_start = time.monotonic()
        await self._sync_equity()

        symbols = self.config.analysis.symbols
        if len(self._open_symbols) >= self.config.risk.max_positions:
            logger.info("max_positions_reached", open=len(self._open_symbols))
            return

        if self.config.analysis.parallel_symbols:
            results = await asyncio.gather(
                *(self.analyze_symbol(s) for s in symbols),
                return_exceptions=True,
            )
        else:
            results = []
            for s in symbols:
                try:
                    results.append(await self.analyze_symbol(s))
                except Exception as e:
                    results.append(e)

        for res in results:
            if isinstance(res, Signal):
                if len(self._open_symbols) >= self.config.risk.max_positions:
                    break
                await self._process_signal(res)
            elif isinstance(res, Exception):
                logger.warning("analysis_exception", error=str(res))

        metrics.loop_duration.observe(time.monotonic() - cycle_start)

    async def run(self) -> None:
        loop_seconds = max(30, self.config.analysis.loop_minutes * 60)
        logger.info("analyzer_started", loop_seconds=loop_seconds, symbols=self.config.analysis.symbols)

        try:
            while not self._stop_event.is_set():
                try:
                    await self._run_one_cycle()
                except Exception as e:
                    logger.error("cycle_error", error=str(e))

                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop_event.wait(), timeout=loop_seconds)
        finally:
            await self.close()

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self.exchange.close()
        logger.info("analyzer_stopped")

    def request_stop(self) -> None:
        logger.info("stop_requested")
        self._stop_event.set()


def _start_api_in_background(analyzer: BitgetFuturesAnalyzer) -> None:
    if not analyzer.config.dashboard.enabled:
        return
    app = create_app(analyzer.db, analyzer.config.dashboard.auth_token)
    thread = threading.Thread(
        target=lambda: app.run(
            host=analyzer.config.dashboard.host,
            port=analyzer.config.dashboard.port,
            debug=False,
            use_reloader=False,
        ),
        name="flask-api",
        daemon=True,
    )
    thread.start()
    logger.info("api_started", port=analyzer.config.dashboard.port)


def main() -> None:
    config = load_config()
    setup_logging(config.logging)
    if config.metrics.enabled:
        metrics.start_metrics_server(config.metrics.port)

    analyzer = BitgetFuturesAnalyzer(config)
    _start_api_in_background(analyzer)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    for sig in (signal_module.SIGINT, signal_module.SIGTERM):
        try:
            loop.add_signal_handler(sig, analyzer.request_stop)
        except NotImplementedError:
            # Windows fallback
            signal_module.signal(sig, lambda *_: analyzer.request_stop())

    try:
        loop.run_until_complete(analyzer.run())
    finally:
        loop.run_until_complete(asyncio.sleep(0))
        loop.close()


if __name__ == "__main__":
    main()
