"""PositionSizing - Broker-aware position sizing.

Calculates permitted monetary risk, stop-distance risk and requested volume
from broker symbol specifications, normalizes volume downward to the broker
volume step, respects min/max volume, recalculates risk and rejects
excessive-risk trades.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from app.core.models import SymbolSpecification


@dataclass
class SizingResult:
    """Outcome of a position-sizing calculation."""

    volume: float
    risk_amount: float
    risk_percent: float
    loss_per_lot: float
    rejected_reason: str | None = None

    @property
    def approved(self) -> bool:
        return self.rejected_reason is None and self.volume > 0


class PositionSizer:
    """Computes broker-constrained trade volume for a given risk budget."""

    def __init__(
        self,
        risk_per_trade_pct: float = 0.25,
        max_risk_percent: float | None = None,
    ) -> None:
        self.risk_per_trade_pct = risk_per_trade_pct
        self.max_risk_percent = (
            max_risk_percent if max_risk_percent is not None else risk_per_trade_pct
        )

    @staticmethod
    def loss_per_lot(
        stop_distance_price: float,
        spec: SymbolSpecification,
        contract_currency_rate: float = 1.0,
    ) -> float:
        """Estimated loss per lot for a given stop distance (account currency)."""
        if stop_distance_price <= 0 or spec.tick_size <= 0:
            return 0.0
        ticks = stop_distance_price / spec.tick_size
        return ticks * spec.tick_value * contract_currency_rate

    @staticmethod
    def normalize_volume_down(volume: float, spec: SymbolSpecification) -> float:
        """Round a requested volume DOWN to a valid broker volume step."""
        if spec.volume_step <= 0:
            return 0.0
        steps = math.floor((volume + 1e-12) / spec.volume_step)
        normalized = steps * spec.volume_step
        # Round to avoid floating point drift.
        decimals = max(0, -math.floor(math.log10(spec.volume_step))) + 2
        return round(normalized, decimals)

    def calculate(
        self,
        equity: float,
        stop_distance_price: float,
        spec: SymbolSpecification,
        contract_currency_rate: float = 1.0,
        risk_per_trade_pct: float | None = None,
    ) -> SizingResult:
        """Calculate a broker-valid, risk-compliant trade volume."""
        pct = self.risk_per_trade_pct if risk_per_trade_pct is None else risk_per_trade_pct

        if equity <= 0:
            return SizingResult(0.0, 0.0, 0.0, 0.0, "invalid_equity")
        if stop_distance_price <= 0:
            return SizingResult(0.0, 0.0, 0.0, 0.0, "invalid_stop_distance")

        allowed_risk = equity * pct / 100.0
        loss_per_lot = self.loss_per_lot(
            stop_distance_price, spec, contract_currency_rate
        )
        if loss_per_lot <= 0:
            return SizingResult(0.0, 0.0, 0.0, 0.0, "invalid_loss_per_lot")

        requested_volume = allowed_risk / loss_per_lot
        volume = self.normalize_volume_down(requested_volume, spec)

        if volume > spec.volume_max:
            volume = self.normalize_volume_down(spec.volume_max, spec)
        if volume < spec.volume_min:
            return SizingResult(
                volume, 0.0, 0.0, loss_per_lot, "below_min_volume"
            )

        risk_amount = volume * loss_per_lot
        risk_percent = risk_amount / equity * 100.0

        # Recalculate after normalization and reject if still over budget.
        if risk_percent > self.max_risk_percent + 1e-9:
            return SizingResult(
                volume, risk_amount, risk_percent, loss_per_lot, "excessive_risk"
            )

        return SizingResult(volume, risk_amount, risk_percent, loss_per_lot)
