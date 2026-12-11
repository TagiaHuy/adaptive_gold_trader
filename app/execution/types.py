"""Execution domain types shared across the execution package."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.core.models import OrderStatus, TradeDirection


class FillingMode(StrEnum):
    """Broker order filling mode."""

    FOK = "FOK"
    IOC = "IOC"
    RETURN = "RETURN"


@dataclass(frozen=True)
class OrderRequest:
    """A validated internal order request."""

    internal_id: str
    symbol: str
    direction: TradeDirection
    volume: float
    price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    deviation_points: int = 10
    filling_mode: FillingMode = FillingMode.IOC
    strategy: str | None = None
    comment: str = ""


@dataclass
class ExecutionResult:
    """Result of an order submission."""

    internal_id: str
    status: OrderStatus
    filled_volume: float
    avg_price: float
    reason: str | None = None
    broker_ticket: str | None = None

    @property
    def is_filled(self) -> bool:
        return self.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED)

    @property
    def is_rejected(self) -> bool:
        return self.status == OrderStatus.REJECTED


@dataclass
class SimulatedPosition:
    """An internal record of an open position."""

    ticket: str
    symbol: str
    direction: TradeDirection
    volume: float
    open_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy: str | None = None
