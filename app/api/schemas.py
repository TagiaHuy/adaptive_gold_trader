"""API request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel


class StatusResponse(BaseModel):
    """Engine status response."""

    status: str
    mode: str
    paused: bool
    emergency_stop: bool
    emergency_reason: str | None = None
    uptime_seconds: float


class ActionResponse(BaseModel):
    """Result of an operator control action."""

    success: bool
    paused: bool
    emergency_stop: bool
    message: str


class EmergencyStopRequest(BaseModel):
    """Body for triggering an emergency stop."""

    reason: str = "manual"


class MonitoringResponse(BaseModel):
    """Monitoring health + alert summary."""

    healthy: bool
    components: dict[str, object]
    uptime_seconds: float
    alerts: list[dict[str, object]]


class ModeRequest(BaseModel):
    """Body for requesting a trading-mode change."""

    mode: str
