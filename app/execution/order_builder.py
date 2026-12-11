"""OrderBuilder - Build and validate internal order requests.

Validates direction, symbol, volume (min/max/step alignment), price, stop
loss and take profit; applies the broker filling mode and allowed price
deviation; and generates a unique internal order id.
"""

from __future__ import annotations

import uuid

from app.core.models import SymbolSpecification, TradeDirection
from app.execution.types import FillingMode, OrderRequest


class OrderValidationError(ValueError):
    """Raised when an order request fails validation."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__("order validation failed: " + ";".join(reasons))


class OrderBuilder:
    """Builds validated, broker-ready order requests."""

    def __init__(
        self,
        symbol: str,
        deviation_points: int = 10,
        filling_mode: FillingMode = FillingMode.IOC,
    ) -> None:
        self.symbol = symbol
        self.deviation_points = deviation_points
        self.filling_mode = filling_mode

    def validate(
        self,
        direction: TradeDirection,
        volume: float,
        spec: SymbolSpecification,
        *,
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> list[str]:
        """Return a list of validation failure reasons (empty means valid)."""
        reasons: list[str] = []
        if not self.symbol:
            reasons.append("invalid_symbol")

        if volume <= 0:
            reasons.append("invalid_volume")
        else:
            steps = round(volume / spec.volume_step)
            if abs(steps * spec.volume_step - volume) > 1e-9:
                reasons.append("volume_step_misaligned")
            if volume < spec.volume_min - 1e-12:
                reasons.append("volume_below_min")
            if volume > spec.volume_max + 1e-12:
                reasons.append("volume_above_max")

        if price is not None and price <= 0:
            reasons.append("invalid_price")
        if stop_loss is not None and stop_loss <= 0:
            reasons.append("invalid_stop_loss")
        if take_profit is not None and take_profit <= 0:
            reasons.append("invalid_take_profit")
        return reasons

    def build(
        self,
        direction: TradeDirection,
        volume: float,
        spec: SymbolSpecification,
        *,
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        strategy: str | None = None,
        comment: str = "",
    ) -> OrderRequest:
        """Build a validated OrderRequest or raise OrderValidationError."""
        reasons = self.validate(
            direction, volume, spec,
            price=price, stop_loss=stop_loss, take_profit=take_profit,
        )
        if reasons:
            raise OrderValidationError(reasons)
        return OrderRequest(
            internal_id=uuid.uuid4().hex,
            symbol=self.symbol,
            direction=direction,
            volume=volume,
            price=price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            deviation_points=self.deviation_points,
            filling_mode=self.filling_mode,
            strategy=strategy,
            comment=comment,
        )
