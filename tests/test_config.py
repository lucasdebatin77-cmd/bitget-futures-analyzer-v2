from pathlib import Path

import pytest
from pydantic import ValidationError

from src.config import load_config


def test_load_config_expands_env_vars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "bitget:\n"
        "  api_key: \"${MY_KEY}\"\n"
        "  api_secret: \"secret\"\n"
        "  passphrase: \"pass\"\n"
        "analysis:\n"
        "  symbols: [BTC/USDT:USDT]\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("MY_KEY", "expanded-value")
    monkeypatch.setenv("CONFIG_PATH", str(cfg_file))
    cfg = load_config(str(cfg_file))
    assert cfg.bitget.api_key == "expanded-value"


def test_load_config_invalid_equity(tmp_path: Path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "risk:\n"
        "  equity_percent: 0.5\n"
        "analysis:\n"
        "  symbols: [BTC/USDT:USDT]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_config(str(cfg_file))


def test_load_config_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_config(str(tmp_path / "nope.yaml"))


def test_load_config_requires_symbols(tmp_path: Path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("bitget:\n  api_key: x\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(str(cfg_file))
