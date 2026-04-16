"""SQLite persistence for signals and closed trades."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from pathlib import Path

from src.signals import Signal

_SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    confidence REAL NOT NULL,
    entry REAL NOT NULL,
    sl REAL NOT NULL,
    tp1 REAL NOT NULL,
    tp2 REAL NOT NULL,
    size REAL NOT NULL,
    leverage INTEGER NOT NULL,
    reason TEXT,
    indicators TEXT,
    sentiment REAL,
    whales TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    pnl REAL
);

CREATE INDEX IF NOT EXISTS idx_signals_symbol_ts ON signals(symbol, timestamp);
CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    equity REAL NOT NULL
);
"""


class SignalDatabase:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(_SCHEMA)

    def insert_signal(self, s: Signal) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO signals
                   (timestamp, symbol, side, confidence, entry, sl, tp1, tp2, size,
                    leverage, reason, indicators, sentiment, whales)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    s.timestamp, s.symbol, s.side, s.confidence, s.entry, s.sl,
                    s.tp1, s.tp2, s.size, s.leverage, s.reason,
                    json.dumps(s.indicators), s.sentiment, s.whales,
                ),
            )
            return int(cur.lastrowid or 0)

    def list_recent(self, limit: int = 50) -> list[dict]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "SELECT * FROM signals ORDER BY id DESC LIMIT ?", (limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            if r.get("indicators"):
                with contextlib.suppress(json.JSONDecodeError):
                    r["indicators"] = json.loads(r["indicators"])
        return rows

    def list_open(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT * FROM signals WHERE status='open'")
            return [dict(r) for r in cur.fetchall()]

    def close_signal(self, signal_id: int, pnl: float, status: str = "closed") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE signals SET status=?, pnl=? WHERE id=?",
                (status, pnl, signal_id),
            )

    def record_equity(self, timestamp: str, equity: float) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO equity_snapshots (timestamp, equity) VALUES (?, ?)",
                (timestamp, equity),
            )

    def latest_equity(self) -> float | None:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "SELECT equity FROM equity_snapshots ORDER BY id DESC LIMIT 1",
            )
            row = cur.fetchone()
        return float(row["equity"]) if row else None
