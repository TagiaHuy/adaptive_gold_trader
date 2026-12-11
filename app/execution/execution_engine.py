"""ExecutionEngine - Orchestrate order submission.

Verifies trading mode (DEMO-only), risk approval, system readiness and
duplicate-order protection before submitting an approved order to an executor,
then interprets the execution result.
"""

from __future__ import annotations

from typing import ClassVar, Protocol

from app.core.models import OrderStatus
from app.execution.types import ExecutionResult, OrderRequest


class OrderExecutor(Protocol):
    """Protocol for an order executor (paper or broker)."""

    def submit(
        self, order: OrderRequest, market_bid: float, market_ask: float
    ) -> ExecutionResult: ...


class ExecutionEngine:
    """Coordinates execution gating and submission."""

    ALLOWED_MODES: ClassVar[frozenset[str]] = frozenset({"demo", "paper"})

    def __init__(self, executor: OrderExecutor, mode: str = "demo") -> None:
        self.executor = executor
        self.mode = mode
        self._seen_ids: set[str] = set()

    @staticmethod
    def _reject(order: OrderRequest, reason: str) -> ExecutionResult:
        return ExecutionResult(
            order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, reason
        )

    def execute(
        self,
        order: OrderRequest,
        *,
        risk_approved: bool,
        system_ready: bool,
        market_bid: float,
        market_ask: float,
    ) -> ExecutionResult:
        """Gate and submit an order, returning the execution result."""
        if self.mode not in self.ALLOWED_MODES:
            return self._reject(order, "mode_not_allowed")
        if not system_ready:
            return self._reject(order, "system_not_ready")
        if not risk_approved:
            return self._reject(order, "risk_not_approved")
        if order.internal_id in self._seen_ids:
            return self._reject(order, "duplicate_order")

        self._seen_ids.add(order.internal_id)
        return self.executor.submit(order, market_bid, market_ask)
