from pathlib import Path

import pytest

from src.api import create_app
from src.database import SignalDatabase
from src.signals import Signal


@pytest.fixture
def client(tmp_path: Path):
    db = SignalDatabase(str(tmp_path / "a.sqlite"))
    db.insert_signal(Signal(
        timestamp="2024-01-01T00:00:00+00:00",
        symbol="BTC/USDT:USDT", side="long", confidence=0.9,
        entry=100, sl=98, tp1=101, tp2=103, size=1, leverage=5,
        reason="t", indicators={}, sentiment=0.7, whales="buying",
    ))
    db.record_equity("2024-01-01T00:00:00+00:00", 10_000.0)
    app = create_app(db, auth_token="secret")
    app.config["TESTING"] = True
    return app.test_client()


def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok"}


def test_signals_requires_auth(client):
    r = client.get("/api/signals")
    assert r.status_code == 401


def test_signals_with_bearer(client):
    r = client.get("/api/signals", headers={"Authorization": "Bearer secret"})
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, list)
    assert data[0]["symbol"] == "BTC/USDT:USDT"


def test_equity_endpoint(client):
    r = client.get("/api/equity?token=secret")
    assert r.status_code == 200
    assert r.get_json() == {"equity": 10_000.0}


def test_auth_disabled_returns_503(tmp_path: Path):
    db = SignalDatabase(str(tmp_path / "b.sqlite"))
    app = create_app(db, auth_token="")
    r = app.test_client().get("/api/signals")
    assert r.status_code == 503
