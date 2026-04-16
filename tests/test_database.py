from pathlib import Path

from src.database import SignalDatabase
from src.signals import Signal


def _make_signal(symbol: str = "BTC/USDT:USDT", side: str = "long") -> Signal:
    return Signal(
        timestamp="2024-01-01T00:00:00+00:00",
        symbol=symbol,
        side=side,
        confidence=0.85,
        entry=100.0,
        sl=98.0,
        tp1=101.5,
        tp2=103.0,
        size=1.0,
        leverage=5,
        reason="test",
        indicators={"rsi_h1": 30.0},
        sentiment=0.7,
        whales="buying",
    )


def test_insert_and_recent(tmp_path: Path):
    db = SignalDatabase(str(tmp_path / "analyzer.sqlite"))
    sid = db.insert_signal(_make_signal())
    assert sid > 0
    rows = db.list_recent(limit=10)
    assert len(rows) == 1
    assert rows[0]["symbol"] == "BTC/USDT:USDT"
    assert rows[0]["status"] == "open"
    assert rows[0]["indicators"] == {"rsi_h1": 30.0}


def test_close_signal(tmp_path: Path):
    db = SignalDatabase(str(tmp_path / "analyzer.sqlite"))
    sid = db.insert_signal(_make_signal())
    db.close_signal(sid, pnl=12.5, status="tp1")
    rows = db.list_recent(limit=1)
    assert rows[0]["status"] == "tp1"
    assert rows[0]["pnl"] == 12.5
    assert db.list_open() == []


def test_equity_snapshot_roundtrip(tmp_path: Path):
    db = SignalDatabase(str(tmp_path / "analyzer.sqlite"))
    assert db.latest_equity() is None
    db.record_equity("2024-01-01T00:00:00+00:00", 10_000.0)
    db.record_equity("2024-01-01T00:01:00+00:00", 10_500.5)
    assert db.latest_equity() == 10_500.5
