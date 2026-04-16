# BitgetFuturesAnalyzer v2.1

Professional cryptocurrency futures analyzer for Bitget USDT perpetuals. v2.1 is a large hardening release of v2.0:
removes placeholder/random logic, adds real sentiment & whale tracking, introduces validated config, SQLite
persistence, Prometheus metrics, tests, graceful shutdown, and container hardening.

> **Disclaimer.** Trading crypto carries significant risk. Historical win rates in the original README were derived
> from a demo engine with randomized inputs and should not be relied on. Validate any strategy with the bundled
> backtest engine on fresh data before real capital.

## Features

- **Multi-timeframe analysis** — 1H context / 15M timing with vectorized indicators (EMA, RSI, MACD, ATR, Bollinger).
- **Real sentiment input** — Fear & Greed index (no more `np.random`).
- **Real whale bias** — order-book imbalance + large-trade detection from live feeds.
- **Funding & open-interest bias** — replaces random funding/crowded-long flags.
- **Env-var + Pydantic config** — `${VAR}` in YAML expands from `.env`; invalid values fail fast.
- **Parallel symbol analysis** — `asyncio.gather` on configurable symbol list.
- **OHLCV cache + circuit breaker + retry/backoff** — resilient to exchange hiccups.
- **SQLite persistence** — signals, equity snapshots, status transitions.
- **Flask API + secured dashboard** — bearer-token auth; nginx reverse-proxy in Docker.
- **Prometheus metrics** — `/metrics` on `:9090` for loop duration, signal counts, equity.
- **Structured logs** — rotating file + stdout, JSON-ready.
- **Graceful shutdown** — SIGINT/SIGTERM close exchange cleanly.
- **Tests** — 31 unit tests covering indicators, signals, DB, config, cache, API, circuit breaker, backtest.

## Quick start

### Docker

```bash
cp .env.example .env     # fill BITGET_* and DASHBOARD_TOKEN
docker compose up -d --build
# Dashboard  http://localhost:8081   (paste DASHBOARD_TOKEN in the input)
# API        http://localhost:8080   (bearer DASHBOARD_TOKEN)
# Metrics    http://localhost:9090/metrics
```

### Local

```bash
./install.sh                       # venv + deps + dirs + config template
source venv/bin/activate
cp .env.example .env               # fill credentials
python -m src.analyzer
```

## Configuration

`config/config.yaml` supports `${ENV_VAR}` anywhere. See `config/config.yaml.template`. Critical values:

| Section | Key | Default | Notes |
|---|---|---|---|
| `bitget` | `api_key/secret/passphrase` | `${...}` | From `.env`. |
| `risk` | `equity_percent` | `0.01` | Must be in `(0, 0.2]`. |
| `risk` | `max_positions` | `3` | Enforced in-memory + SQL. |
| `analysis` | `loop_minutes` | `3` | Min 30s between cycles. |
| `analysis` | `min_confidence` | `0.82` | Score threshold. |
| `analysis` | `parallel_symbols` | `true` | Fan out with `asyncio.gather`. |
| `dashboard` | `auth_token` | `${DASHBOARD_TOKEN}` | **Required** to call `/api/*`. |

## Project layout

```
src/
├── analyzer.py          # async loop orchestrator
├── backtest_engine.py   # vectorized backtest + Sharpe optimizer
├── config.py            # Pydantic schemas + env expansion
├── logging_setup.py     # structlog + rotating files
├── indicators.py        # EMA / RSI / ATR / MACD / Bollinger
├── signals.py           # Signal dataclass + long/short scoring
├── sentiment.py         # Fear & Greed provider
├── whale_tracker.py     # order book + large-trade analysis
├── funding.py           # funding rate + OI bias
├── data_cache.py        # TTL OHLCV cache
├── circuit_breaker.py   # async breaker
├── telegram_notifier.py # retries + webhook fallback
├── database.py          # SQLite signals + equity snapshots
├── metrics.py           # Prometheus counters/gauges/histograms
└── api.py               # Flask API (Bearer auth)

tests/                   # pytest suite
docker/nginx.conf        # reverse-proxy + security headers
dashboard/index.html     # connects to API with bearer token
```

## Testing

```bash
pip install -r requirements-dev.txt
pytest            # 31 tests, ~3s
ruff check src tests
```

## Strategy summary

### Long setup
RSI(H1) < 35, EMA9(M15) > EMA21(M15), volume > 1.5× MA(20), sentiment > 0.6, whales buying, EMA50(H1) > EMA200(H1).

### Short setup
RSI(H1) > 65, EMA9(M15) < EMA21(M15), funding high, crowded long, sentiment < 0.4, whales selling or HTF downtrend.

### Risk model
`SL = price ± ATR(H1) × 1.5`. Position size from 1% risk rule. Leverage capped by `max_leverage` and scaled
inversely to SL distance.

## Backtest

```bash
python -m src.backtest_engine --days 30
python -m src.backtest_engine --days 30 --optimize
```

Output includes win rate, profit factor, total return, max drawdown, Sharpe, final equity, parameter grid.

## Security notes

- Container runs as non-root user `analyzer`, `cap_drop: ALL`, `no-new-privileges`.
- Config is mounted read-only. API & dashboard require bearer token.
- Secrets live in `.env` (gitignored). Never commit API keys.
- Enable 2FA on Bitget and use API keys scoped to futures-only when possible.

## License

MIT.
