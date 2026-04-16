"""Prometheus metrics."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, start_http_server

signals_generated = Counter(
    "analyzer_signals_generated_total",
    "Total signals generated",
    ["symbol", "side"],
)
analyses_total = Counter(
    "analyzer_analyses_total",
    "Total analysis runs",
    ["symbol", "outcome"],
)
analysis_duration = Histogram(
    "analyzer_analysis_duration_seconds",
    "Time spent analyzing one symbol",
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10),
)
loop_duration = Histogram(
    "analyzer_loop_duration_seconds",
    "Full analysis loop duration",
    buckets=(1, 5, 10, 30, 60, 120),
)
current_equity = Gauge("analyzer_current_equity", "Current account equity (USDT)")
open_positions = Gauge("analyzer_open_positions", "Currently open positions tracked")
telegram_errors = Counter("analyzer_telegram_errors_total", "Telegram send errors")

_server_started = False


def start_metrics_server(port: int | None) -> None:
    global _server_started
    if _server_started or not port:
        return
    start_http_server(port)
    _server_started = True
