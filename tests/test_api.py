"""Unit tests: API authentication, endpoints and operator controls."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import warnings

from fastapi.testclient import TestClient
import pytest

from app.api.routes import build_app
from app.api.state import EngineState
from app.core.models import TradeDirection, TradeRecord
from app.monitoring.alert_manager import AlertManager
from app.monitoring.health_monitor import HealthMonitor

warnings.filterwarnings("ignore")


def _client() -> TestClient:
    state = EngineState(mode="demo")
    state.account = {"balance": 10000.0}
    state.market = {"bid": 2299.8, "ask": 2300.0, "regime": "trending_up"}
    health = HealthMonitor()
    health.set_broker_connected(True)
    health.set_db_connected(True)
    health.mark_data()
    return TestClient(build_app(state, health, AlertManager(), read_key="R", control_key="C"))


def test_auth_and_read_endpoints() -> None:
    client = _client()
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"X-API-Key": "R"}).status_code == 200
    assert client.get("/api/account", headers={"X-API-Key": "R"}).json()["balance"] == 10000.0
    mon = client.get("/api/monitoring", headers={"X-API-Key": "R"}).json()
    assert mon["healthy"] is True


def test_authorization_and_emergency_control() -> None:
    client = _client()
    assert client.post("/api/control/pause", headers={"X-API-Key": "R"}).status_code == 403
    es = client.post("/api/control/emergency-stop",
                     headers={"X-API-Key": "C"}, json={"reason": "test"})
    assert es.json()["emergency_stop"] is True
    assert client.post("/api/control/resume", headers={"X-API-Key": "C"}).status_code == 409
    assert client.post("/api/control/reset-emergency",
                       headers={"X-API-Key": "C"}).json()["success"] is True
    assert client.post("/api/control/mode", headers={"X-API-Key": "C"},
                       json={"mode": "live"}).status_code == 400


def test_reconciliation_endpoint() -> None:
    state = EngineState(mode="demo")
    health = HealthMonitor()
    health.set_broker_connected(True)
    health.set_db_connected(True)
    health.mark_data()
    client = TestClient(build_app(state, health, AlertManager(),
                                  read_key="R", control_key="C"))
    resolved = client.get("/api/reconciliation", headers={"X-API-Key": "R"}).json()
    assert resolved["resolved"] is True
    state.set_discrepancies({
        "missing_internal_records": ["orphan"],
        "orphaned_broker_positions": [],
        "mismatched": [],
    })
    report = client.get("/api/reconciliation", headers={"X-API-Key": "R"}).json()
    assert report["resolved"] is False
    assert report["discrepancies"]["missing_internal_records"] == ["orphan"]


def test_runnable_app_factory(tmp_path: Path) -> None:
    from app.core.main import create_app

    app = create_app(database_url=f"sqlite:///{tmp_path / 'app.db'}")
    client = TestClient(app)
    assert client.get("/api/status", headers={"X-API-Key": "read-key"}).status_code == 200
    assert app.state.db.health_check() is True
    app.state.trade_repo.add(TradeRecord(
        symbol="XAUUSD", direction=TradeDirection.BUY, volume=0.05,
        open_price=2300.0, open_time=datetime.now(UTC),
    ))
    assert app.state.trade_repo.count() == 1


def test_dashboard_root_served() -> None:
    client = _client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Adaptive Gold Trader" in resp.text
    assert "/api/status" in resp.text
    assert "Equity curve" in resp.text and "/api/equity" in resp.text


def test_equity_context_execution_logs_endpoints() -> None:
    state = EngineState(mode="demo")
    state.add_equity_point(10000.0)
    state.add_equity_point(10100.0)
    state.add_equity_point(10050.0)
    state.set_timeframe_context({"M5": "up", "H1": "up"})
    state.record_execution({"symbol": "XAUUSD", "status": "filled", "reason": ""})
    state.add_log("INFO", "hello")
    health = HealthMonitor()
    health.set_broker_connected(True)
    health.set_db_connected(True)
    health.mark_data()
    client = TestClient(build_app(state, health, AlertManager(),
                                  read_key="R", control_key="C"))
    h = {"X-API-Key": "R"}
    equity = client.get("/api/equity", headers=h).json()
    assert len(equity["series"]) == 3 and len(equity["drawdown"]) == 3
    assert equity["drawdown"][2]["drawdown"] == pytest.approx(50.0)
    assert client.get("/api/timeframe-context", headers=h).json()["M5"] == "up"
    execs = client.get("/api/execution-history", headers=h).json()
    assert execs[0]["status"] == "filled"
    logs = client.get("/api/logs", headers=h).json()
    assert logs[0]["message"] == "hello"
