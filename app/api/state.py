"""EngineState - In-memory engine/operator state exposed by the API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class EngineState:
    """Holds operator-visible engine state (DEMO only)."""

    mode: str = "demo"
    paused: bool = False
    emergency_stop: bool = False
    emergency_reason: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    account: dict[str, Any] = field(default_factory=dict)
    market: dict[str, Any] = field(default_factory=dict)
    strategy: dict[str, Any] = field(default_factory=dict)
    risk: dict[str, Any] = field(default_factory=dict)
    positions: list[dict[str, Any]] = field(default_factory=list)
    trade_history: list[dict[str, Any]] = field(default_factory=list)
    discrepancies: dict[str, list[str]] = field(default_factory=dict)
    timeframe_context: dict[str, Any] = field(default_factory=dict)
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
