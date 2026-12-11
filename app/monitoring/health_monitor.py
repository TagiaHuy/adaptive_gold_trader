"""HealthMonitor - Track component health and system uptime."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


class HealthMonitor:
    """Tracks broker/database/data health, error counters and uptime."""

    def __init__(self, data_max_age_seconds: int = 60) -> None:
        self._start = datetime.now(UTC)
        self._broker_connected = False
        self._db_connected = False
        self._last_data_ts: datetime | None = None
        self._execution_failures = 0
        self._risk_events = 0
        self._errors = 0
        self.data_max_age_seconds = data_max_age_seconds

    def set_broker_connected(self, ok: bool) -> None:
        self._broker_connected = ok

    def set_db_connected(self, ok: bool) -> None:
        self._db_connected = ok

    def mark_data(self, ts: datetime | None = None) -> None:
        self._last_data_ts = ts or datetime.now(UTC)

    def record_execution_failure(self) -> None:
        self._execution_failures += 1

    def record_risk_event(self) -> None:
        self._risk_events += 1

    def record_error(self) -> None:
        self._errors += 1

    @property
    def uptime_seconds(self) -> float:
        return (datetime.now(UTC) - self._start).total_seconds()

    def data_is_fresh(self) -> bool:
        if self._last_data_ts is None:
            return False
        age = (datetime.now(UTC) - self._last_data_ts).total_seconds()
        return age <= self.data_max_age_seconds

    def check(self) -> dict[str, Any]:
        data_fresh = self.data_is_fresh()
        components = {
            "broker_connected": self._broker_connected,
            "database_connected": self._db_connected,
            "data_fresh": data_fresh,
            "execution_failures": self._execution_failures,
            "risk_events": self._risk_events,
            "errors": self._errors,
        }
        healthy = (
            self._broker_connected
            and self._db_connected
            and data_fresh
            and self._execution_failures == 0
        )
        return {
            "healthy": healthy,
            "components": components,
            "uptime_seconds": round(self.uptime_seconds, 1),
        }
