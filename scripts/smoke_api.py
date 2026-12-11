# ruff: noqa: T201
"""Smoke test for Phase 9 API + monitoring (auth, endpoints, operator controls)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.routes import build_app
from app.api.state import EngineState
from app.monitoring.alert_manager import AlertManager
from app.monitoring.health_monitor import HealthMonitor


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print(f"  OK  {msg}")


def main() -> None:
    state = EngineState(mode="demo")
    state.account = {"balance": 10000.0, "equity": 10050.0, "free_margin": 9000.0}
    state.market = {"bid": 2299.8, "ask": 2300.0, "regime": "trending_up"}
    state.strategy = {"selected": ["TrendFollowingStrategy"], "weights": {"TrendFollowingStrategy": 1.0}}
    state.risk = {"daily_loss_pct": 0.0, "max_drawdown_pct": 0.0}
    state.positions = [{"ticket": "paper-1", "volume": 0.05}]
    state.trade_history = [{"pnl": 5.0}, {"pnl": -3.0}]

    health = HealthMonitor()
    health.set_broker_connected(True)
    health.set_db_connected(True)
    health.mark_data()
    alerts = AlertManager()

    client = TestClient(build_app(state, health, alerts, read_key="R", control_key="C"))
    READ = {"X-API-Key": "R"}
    CTRL = {"X-API-Key": "C"}

    print("Authentication")
    check(client.get("/api/status").status_code == 401, "missing key -> 401")
    check(client.get("/api/status", headers={"X-API-Key": "bad"}).status_code == 401,
          "invalid key -> 401")
    check(client.get("/api/status", headers=READ).status_code == 200, "read key -> 200")

    print("Read endpoints")
    st = client.get("/api/status", headers=READ).json()
    check(st["status"] == "running" and st["mode"] == "demo", "status payload correct")
    check(client.get("/api/account", headers=READ).json()["balance"] == 10000.0,
          "account endpoint")
    check(client.get("/api/market", headers=READ).json()["regime"] == "trending_up",
          "market endpoint")
    check(client.get("/api/strategy", headers=READ).json()["selected"],
          "strategy endpoint")
    check(len(client.get("/api/positions", headers=READ).json()) == 1, "positions endpoint")
    check(len(client.get("/api/trade-history", headers=READ).json()) == 2,
          "trade history endpoint")
    check("daily_loss_pct" in client.get("/api/risk", headers=READ).json(), "risk endpoint")
    mon = client.get("/api/monitoring", headers=READ).json()
    check(mon["healthy"] is True and isinstance(mon["alerts"], list), "monitoring endpoint")

    print("Authorization")
    check(client.post("/api/control/pause", headers=READ).status_code == 403,
          "read key cannot control -> 403")
    check(client.post("/api/control/emergency-stop", headers=READ,
                      json={"reason": "x"}).status_code == 403,
          "read key cannot emergency-stop -> 403")

    print("Operator controls")
    check(client.post("/api/control/pause", headers=CTRL).json()["paused"] is True,
          "pause works")
    check(client.get("/api/status", headers=READ).json()["status"] == "paused",
          "status reflects paused")
    check(client.post("/api/control/resume", headers=CTRL).json()["paused"] is False,
          "resume works")
    es = client.post("/api/control/emergency-stop", headers=CTRL, json={"reason": "test"})
    check(es.json()["emergency_stop"] is True, "emergency stop activates")
    check(client.get("/api/status", headers=READ).json()["emergency_reason"] == "test",
          "emergency reason displayed")
    check(client.post("/api/control/resume", headers=CTRL).status_code == 409,
          "resume blocked while emergency active")
    check(client.post("/api/control/reset-emergency", headers=CTRL).json()["success"] is True,
          "authorized reset works")
    check(client.post("/api/control/resume", headers=CTRL).status_code == 200,
          "resume after reset")

    print("Mode guard (live disabled)")
    check(client.post("/api/control/mode", headers=CTRL, json={"mode": "live"}).status_code == 400,
          "live mode blocked -> 400")
    check(client.post("/api/control/mode", headers=CTRL, json={"mode": "demo"}).status_code == 200,
          "demo mode allowed")

    print("Monitoring degradation")
    health.record_execution_failure()
    check(client.get("/api/monitoring", headers=READ).json()["healthy"] is False,
          "execution failure marks unhealthy")

    print("\nALL API SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
