"""API routes - FastAPI application factory.

Provides authenticated endpoints for engine status, account, market,
strategy, positions, trade history, risk, monitoring and operator controls.
Authentication uses an API key; authorization separates read vs control.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from app.api.dashboard import DASHBOARD_HTML
from app.api.schemas import (
    ActionResponse,
    EmergencyStopRequest,
    ModeRequest,
    MonitoringResponse,
    StatusResponse,
)
from app.api.state import EngineState
from app.broker.mt5_adapter import list_available_symbols
from app.monitoring.alert_manager import AlertManager
from app.monitoring.health_monitor import HealthMonitor


def build_app(
    state: EngineState,
    health: HealthMonitor,
    alerts: AlertManager,
    *,
    read_key: str = "read-key",
    control_key: str = "control-key",
    lifespan=None,
    trading_loop=None,
) -> FastAPI:
    """Build the FastAPI app bound to the given state objects."""
    app = FastAPI(
        title="Adaptive Gold Trader API",
        version="1.0",
        lifespan=lifespan,
    )

    @app.get("/", include_in_schema=False)
    def dashboard() -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    def require_read(
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> None:
        if x_api_key not in {read_key, control_key}:
            raise HTTPException(status_code=401, detail="unauthorized")

    def require_control(
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> None:
        if x_api_key is None:
            raise HTTPException(status_code=401, detail="unauthorized")
        if x_api_key != control_key:
            raise HTTPException(status_code=403, detail="forbidden")

    @app.get("/api/status", response_model=StatusResponse)
    def get_status(_: None = Depends(require_read)) -> StatusResponse:
        return StatusResponse(**state.status())

    @app.get("/api/account")
    def get_account(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.account

    @app.get("/api/market")
    def get_market(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.market

    @app.get("/api/markets")
    def get_markets(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.markets

    @app.get("/api/symbols")
    def get_symbols(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        """List tradable symbols currently visible on the MT5 terminal."""
        try:
            return list_available_symbols()
        except Exception:
            return []

    @app.get("/api/bots")
    def get_bots(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        """Return each style bot's enable flag, limits and latest planning."""
        return state.bots_status()

    @app.get("/api/strategy-weights")
    def get_strategy_weights(_: None = Depends(require_read)) -> dict[str, Any]:
        """Per-bot, per-strategy performance and weights learned from history."""
        return state.strategy_stats

    @app.get("/api/mechanisms")
    def get_mechanisms(_: None = Depends(require_read)) -> dict[str, Any]:
        """Per-bot confidence/forecast mechanism performance and current choice."""
        return {
            "perf": state.mechanism_perf,
            "bots": {
                style: {
                    "confidence_mechanism": cfg.get("confidence_mechanism", "balanced"),
                    "forecast_mechanism": cfg.get("forecast_mechanism", "balanced"),
                    "auto_optimize_mechanisms": bool(cfg.get("auto_optimize_mechanisms", True)),
                }
                for style, cfg in state.bots.items()
            },
        }

    @app.get("/api/strategy")
    def get_strategy(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.strategy

    @app.get("/api/planning")
    def get_planning(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.planning

    @app.get("/api/settings")
    def get_settings(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.trading_settings()

    @app.get("/api/xau-trend")
    def get_xau_trend(_: None = Depends(require_read)) -> dict[str, Any]:
        """Runtime status of the dedicated XAUUSD trend bot."""
        return dict(state.xau_trend)

    @app.post("/api/settings")
    def set_settings(
        body: dict[str, Any], _: None = Depends(require_control)
    ) -> dict[str, Any]:
        state.update_trading_settings(
            symbol=body.get("symbol"),
            symbols=body.get("symbols"),
            bots=body.get("bots"),
            xau_trend=body.get("xau_trend"),
            risk_params=body.get("risk_params"),
            account_login=body.get("account_login"),
            account_password=body.get("account_password"),
            account_server=body.get("account_server"),
            account_path=body.get("account_path"),
        )
        return state.trading_settings()

    @app.get("/api/positions")
    def get_positions(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        return state.positions

    @app.get("/api/pending-orders")
    def get_pending_orders(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        return state.pending_orders

    @app.post("/api/pending-orders/{ticket}/modify")
    def modify_pending_order(
        ticket: str, body: dict[str, Any], _: None = Depends(require_control)
    ) -> dict[str, Any]:
        if trading_loop is None:
            raise HTTPException(status_code=501, detail="trading_loop_not_available")
        ok = trading_loop.modify_pending_order(
            ticket,
            price=body.get("price"),
            stop_loss=body.get("stop_loss"),
            take_profit=body.get("take_profit"),
            volume=body.get("volume"),
        )
        return {"success": ok, "ticket": ticket}

    @app.post("/api/pending-orders/{ticket}/cancel")
    def cancel_pending_order(
        ticket: str, _: None = Depends(require_control)
    ) -> dict[str, Any]:
        if trading_loop is None:
            raise HTTPException(status_code=501, detail="trading_loop_not_available")
        ok = trading_loop.cancel_pending_order(ticket)
        return {"success": ok, "ticket": ticket}

    @app.get("/api/trade-history")
    def get_trade_history(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        return state.trade_history

    @app.get("/api/risk")
    def get_risk(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.risk

    @app.get("/api/monitoring", response_model=MonitoringResponse)
    def get_monitoring(_: None = Depends(require_read)) -> MonitoringResponse:
        snapshot = health.check()
        return MonitoringResponse(
            healthy=bool(snapshot["healthy"]),
            components=snapshot["components"],
            uptime_seconds=float(snapshot["uptime_seconds"]),
            alerts=alerts.to_dicts(),
        )

    @app.get("/api/reconciliation")
    def reconciliation(_: None = Depends(require_read)) -> dict[str, Any]:
        return {
            "resolved": not state.has_discrepancies(),
            "discrepancies": state.discrepancies,
        }

    @app.get("/api/equity")
    def get_equity(_: None = Depends(require_read)) -> dict[str, Any]:
        series = state.equity_series
        peak = 0.0
        drawdown: list[dict[str, Any]] = []
        for point in series:
            equity = float(point.get("equity", 0.0))
            peak = max(peak, equity)
            dd = peak - equity
            dd_pct = (dd / peak * 100.0) if peak > 0 else 0.0
            drawdown.append({
                "timestamp": point.get("timestamp"),
                "drawdown": round(dd, 4),
                "drawdown_pct": round(dd_pct, 4),
            })
        return {"series": series, "drawdown": drawdown}

    @app.get("/api/timeframe-context")
    def get_timeframe_context(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.timeframe_context

    @app.get("/api/execution-history")
    def get_execution_history(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        return state.execution_history

    @app.get("/api/logs")
    def get_logs(_: None = Depends(require_read)) -> list[dict[str, Any]]:
        return state.system_logs

    @app.get("/api/control/state")
    def control_state(_: None = Depends(require_read)) -> dict[str, Any]:
        return state.status()

    @app.post("/api/control/pause", response_model=ActionResponse)
    def pause(_: None = Depends(require_control)) -> ActionResponse:
        state.pause()
        alerts.add("info", "engine paused")
        return ActionResponse(success=True, paused=state.paused,
                              emergency_stop=state.emergency_stop, message="paused")

    @app.post("/api/control/resume", response_model=ActionResponse)
    def resume(_: None = Depends(require_control)) -> ActionResponse:
        if not state.resume():
            raise HTTPException(status_code=409, detail="emergency_stop_active")
        alerts.add("info", "engine resumed")
        return ActionResponse(success=True, paused=state.paused,
                              emergency_stop=state.emergency_stop, message="resumed")

    @app.post("/api/control/emergency-stop", response_model=ActionResponse)
    def emergency_stop(
        body: EmergencyStopRequest, _: None = Depends(require_control)
    ) -> ActionResponse:
        state.trigger_emergency_stop(body.reason)
        alerts.add("critical", f"emergency stop: {body.reason}")
        return ActionResponse(success=True, paused=state.paused,
                              emergency_stop=state.emergency_stop,
                              message="emergency stop activated")

    @app.post("/api/control/reset-emergency", response_model=ActionResponse)
    def reset_emergency(_: None = Depends(require_control)) -> ActionResponse:
        ok = state.reset_emergency_stop(authorized=True)
        return ActionResponse(success=ok, paused=state.paused,
                              emergency_stop=state.emergency_stop,
                              message="reset" if ok else "failed")

    @app.post("/api/control/mode", response_model=ActionResponse)
    def set_mode(body: ModeRequest, _: None = Depends(require_control)) -> ActionResponse:
        if not state.set_mode(body.mode):
            raise HTTPException(status_code=400, detail="live_mode_disabled")
        return ActionResponse(success=True, paused=state.paused,
                              emergency_stop=state.emergency_stop,
                              message=f"mode={state.mode}")

    return app
