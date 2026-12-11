"""ExposureManager - Open-exposure and duplicate-exposure control."""

from __future__ import annotations

from typing import Any

from app.core.models import TradeDirection


class ExposureManager:
    """Enforces maximum open positions, aggregate risk and duplicate control."""

    def __init__(
        self,
        max_open_positions: int = 2,
        max_aggregate_risk_pct: float = 0.75,
    ) -> None:
        self.max_open_positions = max_open_positions
        self.max_aggregate_risk_pct = max_aggregate_risk_pct

    @staticmethod
    def aggregate_risk_pct(existing_positions: list[dict[str, Any]]) -> float:
        """Sum of ``risk_pct`` across existing positions."""
        return sum(float(p.get("risk_pct", 0.0)) for p in existing_positions)

    def validate(
        self,
        existing_positions: list[dict[str, Any]],
        new_risk_pct: float,
        *,
        new_direction: TradeDirection | None = None,
        new_strategy: str | None = None,
    ) -> list[str]:
        """Return rejection reasons for adding a new position."""
        reasons: list[str] = []

        if len(existing_positions) >= self.max_open_positions:
            reasons.append("max_open_positions")

        current = self.aggregate_risk_pct(existing_positions)
        if current + new_risk_pct > self.max_aggregate_risk_pct + 1e-9:
            reasons.append("max_aggregate_risk")

        if new_direction is not None:
            for pos in existing_positions:
                same_dir = pos.get("direction") == new_direction
                same_strat = new_strategy is None or pos.get("strategy") == new_strategy
                if same_dir and same_strat:
                    reasons.append("duplicate_exposure")
                    break

        return reasons
