"""Configuration loading with env-var expansion and Pydantic validation."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator


class BitgetConfig(BaseModel):
    api_key: str = ""
    api_secret: str = ""
    passphrase: str = ""
    sandbox: bool = False


class SentimentConfig(BaseModel):
    twitter_bearer: str = ""
    telegram_token: str = ""
    fear_greed_enabled: bool = True
    groups: list[str] = Field(default_factory=list)


class RiskConfig(BaseModel):
    equity_percent: float = 0.01
    max_positions: int = 3
    max_daily_loss: float = 0.03
    max_drawdown: float = 0.05
    max_leverage: int = 20

    @field_validator("equity_percent")
    @classmethod
    def _check_equity_percent(cls, v: float) -> float:
        if not 0 < v <= 0.2:
            raise ValueError("equity_percent must be in (0, 0.2]")
        return v


class TimeframesConfig(BaseModel):
    context: str = "1h"
    timing: str = "15m"
    confirmation: str = "1m"


class AnalysisConfig(BaseModel):
    loop_minutes: int = 3
    min_confidence: float = 0.82
    parallel_symbols: bool = True
    symbols: list[str]
    timeframes: TimeframesConfig = Field(default_factory=TimeframesConfig)

    @field_validator("min_confidence")
    @classmethod
    def _check_conf(cls, v: float) -> float:
        if not 0 < v <= 1:
            raise ValueError("min_confidence must be in (0, 1]")
        return v


class AlertConfig(BaseModel):
    telegram_token: str = ""
    chat_id: str = ""
    webhook_url: str = ""
    min_confidence: float = 0.82
    retries: int = 3


class IndicatorsConfig(BaseModel):
    rsi_period: int = 14
    rsi_oversold: int = 35
    rsi_overbought: int = 65
    ema_fast: int = 9
    ema_slow: int = 21
    ema_trend: int = 50
    ema_htf: int = 200
    atr_period: int = 14
    atr_multiplier_sl: float = 1.5
    bb_period: int = 20
    bb_std: float = 2


class BacktestConfig(BaseModel):
    enabled: bool = True
    days: int = 30
    optimize: bool = False
    target_winrate: float = 0.82
    target_pf: float = 2.1


class LoggingConfig(BaseModel):
    level: str = "INFO"
    file: str = "logs/analyzer_v2.log"
    max_bytes: int = 10 * 1024 * 1024
    backup_count: int = 5
    json_format: bool = False


class DashboardConfig(BaseModel):
    enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 8080
    refresh_interval: int = 60
    auth_token: str = ""


class DatabaseConfig(BaseModel):
    path: str = "data/analyzer.sqlite"


class CacheConfig(BaseModel):
    ohlcv_ttl_seconds: int = 60


class CircuitBreakerConfig(BaseModel):
    failure_threshold: int = 5
    reset_timeout_seconds: int = 60


class MetricsConfig(BaseModel):
    enabled: bool = True
    port: int = 9090


class AppConfig(BaseModel):
    bitget: BitgetConfig = Field(default_factory=BitgetConfig)
    sentiment: SentimentConfig = Field(default_factory=SentimentConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    analysis: AnalysisConfig
    alert: AlertConfig = Field(default_factory=AlertConfig)
    indicators: IndicatorsConfig = Field(default_factory=IndicatorsConfig)
    backtest: BacktestConfig = Field(default_factory=BacktestConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    circuit_breaker: CircuitBreakerConfig = Field(default_factory=CircuitBreakerConfig)
    metrics: MetricsConfig = Field(default_factory=MetricsConfig)


def load_config(path: str | None = None) -> AppConfig:
    """Load YAML config, expand ${VARS}, validate with Pydantic."""
    load_dotenv(override=False)

    config_path = Path(path or os.environ.get("CONFIG_PATH", "config/config.yaml"))
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    raw = config_path.read_text(encoding="utf-8")
    expanded = os.path.expandvars(raw)
    data = yaml.safe_load(expanded) or {}

    return AppConfig.model_validate(data)
