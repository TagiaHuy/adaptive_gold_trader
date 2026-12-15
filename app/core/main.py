"""Adaptive Gold Trader application entry point (DEMO only).

Loads configuration, configures logging, wires monitoring and operator state
and exposes the FastAPI application. Live trading is disabled by design.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.api.routes import build_app
from app.api.state import EngineState
from app.core.config import ConfigLoader
from app.core.engine_loop import TradingLoop
from app.monitoring.alert_manager import AlertManager
from app.monitoring.health_monitor import HealthMonitor
from app.storage.database import Database
from app.storage.repository import (
    RiskDecisionRepository,
    StrategyWeightRepository,
    TradeRepository,
)

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_ENGINE_MUTEX = None
_LOCK_PATH = Path(__file__).resolve().parents[2] / "data" / "engine.lock"


def _pid_alive(pid: int) -> bool:
    """True when a process with this PID is still running."""
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return code.value == 259  # STILL_ACTIVE


def _acquire_startup_lock(path: Path | None = None) -> bool:
    """Create data/engine.lock unless a live engine already holds it.

    This runs before the (slow) MT5 initialisation so a duplicate process exits
    immediately instead of hanging and later fighting over the port/orders.
    """
    lock = path or _LOCK_PATH
    lock.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError:
            try:
                pid = int(lock.read_text(encoding="utf-8").strip() or "0")
            except (OSError, ValueError):
                pid = 0
            if _pid_alive(pid):
                return False
            try:
                lock.unlink()
            except OSError:
                return False
            continue
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        return True
    return False


def _port_in_use(host: str = "127.0.0.1", port: int = 8000) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0



def _acquire_engine_lock(name: str = "Local\\AdaptiveGoldTraderEngine") -> bool:
    """Return False when another engine process already holds the lock.

    Two servers trading the same account fight over the same stop orders
    (each modifies/re-arms the other's tickets), so only one may run.
    """
    global _ENGINE_MUTEX
    if os.name != "nt":
        return True
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return True  # cannot create a mutex -> do not block startup
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False
    _ENGINE_MUTEX = handle
    return True



def configure_logging(level: str = "INFO") -> None:
    """Configure basic application logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format=_LOG_FORMAT,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage trading loop lifecycle with the FastAPI server."""
    loop: TradingLoop | None = app.state.trading_loop
    if loop is not None:
        loop.start()
        app.state.health.set_broker_connected(loop.is_running)
        app.state.alerts.add("info", "trading loop started (DEMO)")
    try:
        yield
    finally:
        if loop is not None:
            loop.stop()
            app.state.health.set_broker_connected(False)
            app.state.alerts.add("info", "trading loop stopped")


def create_app(database_url: str | None = None) -> FastAPI:
    """Build the wired application (safe to import; no server started)."""
    level = "INFO"
    try:
        loaded = ConfigLoader().load()
        app_cfg = loaded.get("app", {})
        if isinstance(app_cfg, dict):
            level = str(app_cfg.get("log_level", "INFO"))
    except Exception:  # configuration is optional at startup
        level = "INFO"

    configure_logging(level)
    log = logging.getLogger("adaptive_gold_trader")
    log.info("Starting Adaptive Gold Trader (DEMO only)")

    state = EngineState(mode="demo")
    state.load_settings()
    health = HealthMonitor()
    health.set_broker_connected(False)
    health.mark_data()
    alerts = AlertManager()

    db: Database | None = None
    try:
        db = Database(database_url or "sqlite:///./data/adaptive_gold_trader.db")
        db.init_schema()
        connected = db.health_check()
        health.set_db_connected(connected)
        if not connected:
            health.record_error()
            alerts.add("critical", "database health check failed")
    except Exception:  # database is optional; degrade safely
        db = None
        health.set_db_connected(False)
        health.record_error()
        alerts.add("critical", "database initialization failed")

    trading_loop = TradingLoop(state=state)

    app = build_app(state, health, alerts, lifespan=lifespan, trading_loop=trading_loop)
    app.state.engine = state
    app.state.health = health
    app.state.alerts = alerts
    app.state.trading_loop = trading_loop
    if db is not None:
        app.state.db = db
        app.state.trade_repo = TradeRepository(db)
        app.state.risk_repo = RiskDecisionRepository(db)
        app.state.weight_repo = StrategyWeightRepository(db)
    return app


def main() -> None:
    """Run the application with uvicorn."""
    log = logging.getLogger("adaptive_gold_trader")
    if not _acquire_startup_lock():
        log.error(
            "another Adaptive Gold Trader engine is starting/running; exiting"
        )
        return
    if _port_in_use():
        log.error("port 8000 is already in use; exiting")
        return
    if not _acquire_engine_lock():
        log.error("another Adaptive Gold Trader engine is already running; exiting")
        return
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
