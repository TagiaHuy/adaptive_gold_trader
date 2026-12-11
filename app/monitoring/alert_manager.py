"""AlertManager - Collect and expose system alerts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass
class Alert:
    """A single alert record."""

    level: str
    message: str
    timestamp: datetime


class AlertManager:
    """Stores recent alerts with bounded retention."""

    def __init__(self, max_alerts: int = 200) -> None:
        self._alerts: list[Alert] = []
        self.max_alerts = max_alerts

    def add(self, level: str, message: str) -> Alert:
        alert = Alert(level=level, message=message, timestamp=datetime.now(UTC))
        self._alerts.append(alert)
        if len(self._alerts) > self.max_alerts:
            self._alerts = self._alerts[-self.max_alerts :]
        return alert

    def recent(self, n: int = 50) -> list[Alert]:
        return self._alerts[-n:]

    def clear(self) -> None:
        self._alerts.clear()

    def to_dicts(self, n: int = 50) -> list[dict[str, Any]]:
        return [
            {"level": a.level, "message": a.message, "timestamp": a.timestamp.isoformat()}
            for a in self.recent(n)
        ]
