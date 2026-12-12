"""Abstract base class for broker adapters.

Defines the interface that every broker adapter must implement.
The MT5 adapter lives in ``mt5_adapter.py`` and is lazily imported so
Linux / CI environments without the MetaTrader5 package can still import
this module.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.core.models import SymbolSpecification, Tick, TradeDirection
from app.execution.types import ExecutionResult, FillingMode, OrderRequest


class BaseBroker(ABC):
    """Abstract interface for a broker adapter."""

    @abstractmethod
    def initialize(self) -> bool:
        """Initialize the broker connection. Returns True on success."""
        ...

    @abstractmethod
    def shutdown(self) -> None:
        """Close the broker connection."""
        ...

    @abstractmethod
    def is_connected(self) -> bool:
        """Return True if the broker is connected."""
        ...

    @abstractmethod
    def get_account_info(self) -> dict[str, Any]:
        """Return account information from the broker."""
        ...

    @abstractmethod
    def get_symbol_spec(self, symbol: str) -> SymbolSpecification | None:
        """Return symbol specification for the given symbol, or None if unknown."""
        ...

    @abstractmethod
    def get_tick(self, symbol: str) -> Tick | None:
        """Return the current bid/ask tick for the symbol, or None if unavailable."""
        ...

    @abstractmethod
    def place_order(
        self, order: OrderRequest, market_bid: float, market_ask: float
    ) -> ExecutionResult:
        """Submit an order to the broker.

        Implements the :class:`app.execution.execution_engine.OrderExecutor`
        protocol so it can be passed directly to :class:`ExecutionEngine`.
        """
        ...

    @abstractmethod
    def get_positions(self) -> list[dict[str, Any]]:
        """Return open positions from the broker as a list of dicts."""
        ...

    @abstractmethod
    def get_pending_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Return active pending orders (limit/stop) as a list of dicts."""
        ...

    @abstractmethod
    def modify_position(
        self, ticket: str | int, stop_loss: float | None, take_profit: float | None
    ) -> bool:
        """Modify stop loss / take profit for an open position. Returns True on success."""
        ...

    @abstractmethod
    def modify_order(
        self,
        ticket: str | int,
        *,
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        volume: float | None = None,
    ) -> bool:
        """Modify a pending order's price / SL / TP / volume. Returns True on success."""
        ...

    @abstractmethod
    def cancel_order(self, ticket: str | int) -> bool:
        """Cancel a pending order by ticket. Returns True on success."""
        ...

    @abstractmethod
    def close_position(self, ticket: str | int) -> bool:
        """Close an open position by ticket. Returns True on success."""
        ...