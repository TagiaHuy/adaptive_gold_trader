"""PositionManager - Track and manage open positions (simulated).

Retrieves open positions, modifies stop loss / take profit, closes and
partially closes positions, and detects external position modifications.
"""

from __future__ import annotations

from typing import Any

from app.execution.types import ExecutionResult, OrderRequest, SimulatedPosition


class PositionManager:
    """In-memory position registry for paper/demo execution."""

    def __init__(self) -> None:
        self._positions: dict[str, SimulatedPosition] = {}

    def open_from_result(
        self, order: OrderRequest, result: ExecutionResult
    ) -> SimulatedPosition | None:
        """Create an internal position from a filled execution result."""
        if not result.is_filled or result.filled_volume <= 0:
            return None
        ticket = result.broker_ticket or order.internal_id
        position = SimulatedPosition(
            ticket=ticket,
            symbol=order.symbol,
            direction=order.direction,
            volume=result.filled_volume,
            open_price=result.avg_price,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            strategy=order.strategy,
        )
        self._positions[ticket] = position
        return position

    def get_open_positions(self) -> list[SimulatedPosition]:
        return list(self._positions.values())

    def get(self, ticket: str) -> SimulatedPosition | None:
        return self._positions.get(ticket)

    def modify_stop_loss(self, ticket: str, new_sl: float) -> bool:
        position = self._positions.get(ticket)
        if position is None or new_sl <= 0:
            return False
        position.stop_loss = new_sl
        return True

    def modify_take_profit(self, ticket: str, new_tp: float) -> bool:
        position = self._positions.get(ticket)
        if position is None or new_tp <= 0:
            return False
        position.take_profit = new_tp
        return True

    def close_position(self, ticket: str) -> SimulatedPosition | None:
        return self._positions.pop(ticket, None)

    def partial_close(self, ticket: str, volume: float) -> SimulatedPosition | None:
        position = self._positions.get(ticket)
        if position is None or volume <= 0 or volume >= position.volume:
            return None
        remaining = round(position.volume - volume, 8)
        if remaining <= 0:
            self._positions.pop(ticket, None)
            return None
        position.volume = remaining
        return position

    def detect_external_modifications(
        self, broker_snapshot: dict[str, dict[str, Any]]
    ) -> list[str]:
        """Return internal tickets whose broker state differs from records."""
        changed: list[str] = []
        for ticket, position in self._positions.items():
            snap = broker_snapshot.get(ticket)
            if snap is None:
                continue
            volume_diff = abs(float(snap.get("volume", position.volume)) - position.volume)
            sl_diff = snap.get("stop_loss") != position.stop_loss
            tp_diff = snap.get("take_profit") != position.take_profit
            if volume_diff > 1e-9 or sl_diff or tp_diff:
                changed.append(ticket)
        return changed
