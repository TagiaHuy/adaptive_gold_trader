"""PaperExecutor - Deterministic simulated order execution.

Simulates fills including spread (via bid/ask), slippage, commission and
optional partial fills. Intended for deterministic testing and paper trading.
"""

from __future__ import annotations

from app.core.models import OrderStatus, TradeDirection
from app.execution.types import ExecutionResult, OrderRequest


class PaperExecutor:
    """Simulates order execution without a broker."""

    def __init__(
        self,
        commission_per_lot: float = 0.0,
        slippage_price: float = 0.0,
        allow_partial: bool = False,
        fill_ratio: float = 1.0,
    ) -> None:
        self.commission_per_lot = commission_per_lot
        self.slippage_price = slippage_price
        self.allow_partial = allow_partial
        self.fill_ratio = fill_ratio
        self.last_commission: float = 0.0

    def submit(
        self, order: OrderRequest, market_bid: float, market_ask: float
    ) -> ExecutionResult:
        """Simulate submitting an order at the given market quotes."""
        if market_bid <= 0 or market_ask <= 0 or market_ask <= market_bid:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "invalid_market"
            )

        if order.direction == TradeDirection.BUY:
            fill = market_ask + self.slippage_price
        else:
            fill = market_bid - self.slippage_price
        fill = round(fill, 5)

        volume = order.volume
        if self.allow_partial:
            volume = round(order.volume * self.fill_ratio, 8)

        if volume <= 0:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "no_fill"
            )

        if volume >= order.volume - 1e-9:
            status = OrderStatus.FILLED
            volume = order.volume
        else:
            status = OrderStatus.PARTIALLY_FILLED

        self.last_commission = round(volume * self.commission_per_lot, 4)
        ticket = f"paper-{order.internal_id[:8]}"
        return ExecutionResult(
            internal_id=order.internal_id,
            status=status,
            filled_volume=volume,
            avg_price=fill,
            broker_ticket=ticket,
        )
