"""EngineState - In-memory engine/operator state exposed by the API."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

# Where the user's trading settings are persisted so they survive restarts.
_SETTINGS_PATH = os.environ.get(
    "AGT_SETTINGS_PATH", os.path.join("data", "trading_settings.json")
)


@dataclass
class EngineState:
    """Holds operator-visible engine state (DEMO only)."""

    mode: str = "demo"
    paused: bool = False
    emergency_stop: bool = False
    emergency_reason: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    symbol: str = ""
    symbols: list[str] = field(default_factory=list)
    account: dict[str, Any] = field(default_factory=dict)
    account_login: int = 5060242394
    account_password: str = ""
    account_server: str = "MetaQuotes-Demo"
    account_path: str = ""
    market: dict[str, Any] = field(default_factory=dict)
    markets: dict[str, dict[str, Any]] = field(default_factory=dict)
    strategy: dict[str, Any] = field(default_factory=dict)
    risk: dict[str, Any] = field(default_factory=dict)
    planning: dict[str, Any] = field(default_factory=dict)
    xau_trend_settings: dict[str, Any] = field(
        default_factory=lambda: {
            "enabled": False,
            "symbol": "XAUUSD",
            "trend_timeframe": "M1",
            "volume": 0.01,
            "entry_buffer_atr": 0.50,
            "stop_atr": 1.00,
            "trail_start_atr": 0.0,
            "trail_lock_atr": 0.05,
            "trail_distance_atr": 0.20,
            "min_trail_step_atr": 0.03,
            "max_spread_atr": 0.35,
            "reprice_step_atr": 0.10,
            "reprice_min_seconds": 1.0,
            "cancel_opposite_on_fill": True,
            "single_side_trail": True,
        }
    )
    xau_trend: dict[str, Any] = field(default_factory=dict)
    bots: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {
            "buy": {
                "enabled": True,
                "max_orders": 2,
                "trading_style": "intraday",
                "trade_management_enabled": True,
                "breakeven_points": 1.5,
                "trailing_start_points": 2.5,
                "trailing_distance": 1.5,
                "limit_orders_enabled": False,
                "limit_order_offset": 1.0,
                "limit_order_timeout_seconds": 900,
                "limit_order_cancel_stale": True,
                "entry_cooldown_seconds": 30.0,
                "confidence_mechanism": "balanced",
                "forecast_mechanism": "balanced",
                "auto_optimize_mechanisms": True,
                "strategy_mode": "adaptive",
                "counter_max_consecutive_losses": 3,
                "counter_cooldown_seconds": 3600,
                "counter_z_score": 2.0,
                "counter_rsi_oversold": 30.0,
                "counter_rsi_overbought": 70.0,
                "counter_adx_veto": 20.0,
                "min_confidence": 0.5,
                "min_trend_alignment": 0.55,
                "skip_uncertain_regime": True,
                "counter_fallback_adaptive": True,
            },
            "sell": {
                "enabled": True,
                "max_orders": 2,
                "trading_style": "intraday",
                "trade_management_enabled": True,
                "breakeven_points": 1.5,
                "trailing_start_points": 2.5,
                "trailing_distance": 1.5,
                "limit_orders_enabled": False,
                "limit_order_offset": 1.0,
                "limit_order_timeout_seconds": 900,
                "limit_order_cancel_stale": True,
                "entry_cooldown_seconds": 30.0,
                "confidence_mechanism": "balanced",
                "forecast_mechanism": "balanced",
                "auto_optimize_mechanisms": True,
                "strategy_mode": "adaptive",
                "counter_max_consecutive_losses": 3,
                "counter_cooldown_seconds": 3600,
                "counter_z_score": 2.0,
                "counter_rsi_oversold": 30.0,
                "counter_rsi_overbought": 70.0,
                "counter_adx_veto": 20.0,
                "min_confidence": 0.5,
                "min_trend_alignment": 0.55,
                "skip_uncertain_regime": True,
                "counter_fallback_adaptive": True,
            },
        }
    )
    bot_planning: dict[str, dict[str, Any]] = field(default_factory=dict)
    strategy_stats: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    mechanism_perf: dict[str, dict[str, dict[str, dict[str, Any]]]] = field(default_factory=dict)
    risk_params: dict[str, Any] = field(
        default_factory=lambda: {
            "risk_per_trade_pct": 0.25,
            "reward_risk_ratio": 1.5,
            "max_aggregate_risk_pct": 0.75,
            "slippage_points": 1.0,
            "commission_per_lot": 7.0,
            "low_vol_mult": 0.75,
            "high_vol_mult": 1.35,
        }
    )
    positions: list[dict[str, Any]] = field(default_factory=list)
    pending_orders: list[dict[str, Any]] = field(default_factory=list)
    trade_history: list[dict[str, Any]] = field(default_factory=list)
    discrepancies: dict[str, list[str]] = field(default_factory=dict)
    timeframe_context: dict[str, Any] = field(default_factory=dict)
    timeframe_contexts: dict[str, dict[str, Any]] = field(default_factory=dict)
    equity_series: list[dict[str, Any]] = field(default_factory=list)
    execution_history: list[dict[str, Any]] = field(default_factory=list)
    system_logs: list[dict[str, Any]] = field(default_factory=list)

    def is_live(self) -> bool:
        return self.mode == "live"

    def set_mode(self, mode: str) -> bool:
        """Only DEMO/paper modes are permitted (live is disabled by design)."""
        if mode not in {"demo", "paper"}:
            return False
        self.mode = mode
        return True

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> bool:
        """Resume only if no emergency stop is active."""
        if self.emergency_stop:
            return False
        self.paused = False
        return True

    def trigger_emergency_stop(self, reason: str) -> None:
        self.emergency_stop = True
        self.emergency_reason = reason
        self.paused = True

    def reset_emergency_stop(self, authorized: bool) -> bool:
        if not authorized:
            return False
        self.emergency_stop = False
        self.emergency_reason = None
        return True

    def set_discrepancies(self, report: dict[str, list[str]]) -> None:
        """Store the latest reconciliation report."""
        self.discrepancies = report

    def set_timeframe_context(self, context: dict[str, Any]) -> None:
        """Store the current multi-timeframe context."""
        self.timeframe_context = context

    def add_equity_point(self, equity: float, timestamp: datetime | None = None) -> None:
        """Append an equity snapshot (bounded)."""
        ts = timestamp or datetime.now(UTC)
        self.equity_series.append({"timestamp": ts.isoformat(), "equity": float(equity)})
        self.equity_series = self.equity_series[-1000:]

    def record_execution(self, entry: dict[str, Any]) -> None:
        """Record an execution event (bounded)."""
        self.execution_history.append(entry)
        self.execution_history = self.execution_history[-200:]

    def add_log(self, level: str, message: str) -> None:
        """Record a system log line (bounded)."""
        self.system_logs.append({
            "level": level,
            "message": message,
            "timestamp": datetime.now(UTC).isoformat(),
        })
        self.system_logs = self.system_logs[-200:]

    def has_discrepancies(self) -> bool:
        return any(self.discrepancies.values())

    def trading_mode(self) -> str:
        return self.mode

    def trading_settings(self) -> dict[str, Any]:
        """Return the current trading-style settings."""
        return {
            "symbol": self.symbol,
            "symbols": list(self.symbols),
            "bots": {k: dict(v) for k, v in self.bots.items()},
            "xau_trend_settings": dict(self.xau_trend_settings),
            "risk_params": dict(self.risk_params),
            "account_login": self.account_login,
            "account_server": self.account_server,
            "account_path": self.account_path,
        }

    def bots_status(self) -> list[dict[str, Any]]:
        """Return per-(symbol, bot) configuration and latest planning."""
        symbols = [s for s in (self.symbols or []) if s] or (
            [self.symbol] if self.symbol else []
        )
        result: list[dict[str, Any]] = []
        for sym in symbols:
            for style, cfg in self.bots.items():
                plan = (
                    self.bot_planning.get(f"{sym}:{style}")
                    or self.bot_planning.get(style)
                    or {}
                )
                result.append(
                    {
                        "style": style,
                        "symbol": sym,
                        "enabled": bool(cfg.get("enabled", False)),
                        "max_orders": int(cfg.get("max_orders", 2)),
                        "trading_style": str(cfg.get("trading_style", "intraday")),
                        "entry_cooldown_seconds": float(cfg.get("entry_cooldown_seconds", 30.0)),
                        "confidence_mechanism": cfg.get("confidence_mechanism", "balanced"),
                        "forecast_mechanism": cfg.get("forecast_mechanism", "balanced"),
                        "auto_optimize_mechanisms": bool(cfg.get("auto_optimize_mechanisms", True)),
                        "planning": dict(plan),
                    }
                )
        return result

    def load_settings(self) -> None:
        """Load persisted trading settings from disk (best-effort)."""
        try:
            with open(_SETTINGS_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        if data.get("symbol"):
            self.symbol = str(data.get("symbol")).strip()
        if isinstance(data.get("symbols"), list):
            self.symbols = [str(s).strip() for s in data["symbols"] if str(s).strip()]
        if isinstance(data.get("bots"), dict):
            for key, value in data["bots"].items():
                if isinstance(value, dict) and str(key) in self.bots:
                    self.bots[str(key)].update(value)
        if isinstance(data.get("xau_trend_settings"), dict):
            merged = dict(self.xau_trend_settings)
            for key in merged:
                if key in data["xau_trend_settings"]:
                    merged[key] = data["xau_trend_settings"][key]
            self.xau_trend_settings = merged
        if isinstance(data.get("risk_params"), dict):
            for key, value in data["risk_params"].items():
                if key in self.risk_params and isinstance(value, (int, float)):
                    self.risk_params[key] = float(value)
        if data.get("account_login") is not None:
            try:
                self.account_login = int(data["account_login"])
            except (TypeError, ValueError):
                pass
        if data.get("account_password") is not None:
            self.account_password = str(data["account_password"])
        if data.get("account_server") is not None:
            self.account_server = str(data["account_server"])
        if data.get("account_path") is not None:
            self.account_path = str(data["account_path"])

    def save_settings(self) -> None:
        """Persist trading settings to disk (best-effort)."""
        payload = {
            "symbol": self.symbol,
            "symbols": list(self.symbols),
            "bots": {k: dict(v) for k, v in self.bots.items()},
            "xau_trend_settings": dict(self.xau_trend_settings),
            "risk_params": dict(self.risk_params),
            "account_login": self.account_login,
            "account_password": self.account_password,
            "account_server": self.account_server,
            "account_path": self.account_path,
        }
        try:
            directory = os.path.dirname(_SETTINGS_PATH)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(_SETTINGS_PATH, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        except OSError:
            pass

    def update_trading_settings(
        self,
        symbol: str | None = None,
        symbols: list[str] | None = None,
        bots: dict[str, dict[str, Any]] | None = None,
        xau_trend: dict[str, Any] | None = None,
        risk_params: dict[str, Any] | None = None,
        account_login: int | None = None,
        account_password: str | None = None,
        account_server: str | None = None,
        account_path: str | None = None,
    ) -> None:
        """Update trading-style settings (partial update)."""
        if symbol is not None:
            cleaned = str(symbol).strip()
            if cleaned:
                self.symbol = cleaned
        if symbols is not None:
            cleaned_list: list[str] = []
            seen: set[str] = set()
            for s in symbols:
                t = str(s).strip()
                if t and t not in seen:
                    seen.add(t)
                    cleaned_list.append(t)
            self.symbols = cleaned_list[:10]
        if bots is not None:
            for key, value in bots.items():
                if str(key) not in self.bots or not isinstance(value, dict):
                    continue
                entry = self.bots[str(key)]
                if "enabled" in value:
                    entry["enabled"] = bool(value["enabled"])
                mo = value.get("max_orders")
                if isinstance(mo, int) and 0 <= mo <= 100:
                    entry["max_orders"] = mo
                ts = value.get("trading_style")
                if isinstance(ts, str) and ts.strip().lower() in {"intraday", "swing"}:
                    entry["trading_style"] = ts.strip().lower()
                if "trade_management_enabled" in value:
                    entry["trade_management_enabled"] = bool(value["trade_management_enabled"])
                if "limit_orders_enabled" in value:
                    entry["limit_orders_enabled"] = bool(value["limit_orders_enabled"])
                if "limit_order_cancel_stale" in value:
                    entry["limit_order_cancel_stale"] = bool(value["limit_order_cancel_stale"])
                timeout = value.get("limit_order_timeout_seconds")
                if isinstance(timeout, (int, float)):
                    entry["limit_order_timeout_seconds"] = max(0.0, float(timeout))
                cd = value.get("entry_cooldown_seconds")
                if isinstance(cd, (int, float)):
                    entry["entry_cooldown_seconds"] = max(0.0, float(cd))
                for f in ("breakeven_points", "trailing_start_points", "trailing_distance", "limit_order_offset"):
                    v = value.get(f)
                    if isinstance(v, (int, float)):
                        entry[f] = max(0.0, float(v))
                for f in ("confidence_mechanism", "forecast_mechanism"):
                    v = value.get(f)
                    if isinstance(v, str) and v.strip():
                        entry[f] = v.strip()
                if "auto_optimize_mechanisms" in value:
                    entry["auto_optimize_mechanisms"] = bool(value["auto_optimize_mechanisms"])
                if "strategy_mode" in value:
                    mode = str(value["strategy_mode"]).strip()
                    if mode in ("adaptive", "trend", "counter"):
                        entry["strategy_mode"] = mode
                cl = value.get("counter_max_consecutive_losses")
                if isinstance(cl, (int, float)):
                    entry["counter_max_consecutive_losses"] = max(0, int(cl))
                cc = value.get("counter_cooldown_seconds")
                if isinstance(cc, (int, float)):
                    entry["counter_cooldown_seconds"] = max(0.0, float(cc))
                for f in ("counter_z_score", "counter_rsi_oversold", "counter_rsi_overbought", "counter_adx_veto"):
                    cv = value.get(f)
                    if isinstance(cv, (int, float)):
                        entry[f] = max(0.0, float(cv))
                mc = value.get("min_confidence")
                if isinstance(mc, (int, float)):
                    entry["min_confidence"] = min(1.0, max(0.0, float(mc)))
                ma = value.get("min_trend_alignment")
                if isinstance(ma, (int, float)):
                    entry["min_trend_alignment"] = min(1.0, max(0.0, float(ma)))
                if "skip_uncertain_regime" in value:
                    entry["skip_uncertain_regime"] = bool(value["skip_uncertain_regime"])
                if "counter_fallback_adaptive" in value:
                    entry["counter_fallback_adaptive"] = bool(value["counter_fallback_adaptive"])
        if xau_trend is not None and isinstance(xau_trend, dict):
            merged = dict(self.xau_trend_settings)
            for key, current in list(merged.items()):
                if key not in xau_trend:
                    continue
                value = xau_trend[key]
                try:
                    if isinstance(current, bool):
                        merged[key] = bool(value)
                    elif isinstance(current, (int, float)):
                        merged[key] = max(0.0, float(value))
                    elif isinstance(current, str):
                        text = str(value).strip()
                        if text:
                            merged[key] = (
                                text.upper() if key == "trend_timeframe" else text
                            )
                except (TypeError, ValueError):
                    continue
            self.xau_trend_settings = merged
        if risk_params is not None:
            for key, value in risk_params.items():
                if key in self.risk_params and isinstance(value, (int, float)):
                    self.risk_params[key] = float(value)
        if account_login is not None:
            try:
                self.account_login = int(account_login)
            except (TypeError, ValueError):
                pass
        if account_password is not None and str(account_password) != "":
            self.account_password = str(account_password)
        if account_server is not None and str(account_server).strip():
            self.account_server = str(account_server).strip()
        if account_path is not None:
            self.account_path = str(account_path).strip()
        self.save_settings()

    def status(self) -> dict[str, Any]:
        running = not self.paused and not self.emergency_stop
        return {
            "status": "running" if running else "paused",
            "mode": self.trading_mode(),
            "paused": self.paused,
            "emergency_stop": self.emergency_stop,
            "emergency_reason": self.emergency_reason,
            "uptime_seconds": round((datetime.now(UTC) - self.started_at).total_seconds(), 1),
        }
