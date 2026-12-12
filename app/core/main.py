"""Adaptive Gold Trader application entry point (DEMO only).

Loads configuration, configures logging, wires monitoring and operator state
and exposes the FastAPI application. Live trading is disabled by design.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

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
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
