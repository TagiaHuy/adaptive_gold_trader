"""MarginManager - Free-margin and margin-reserve validation."""

from __future__ import annotations


class MarginManager:
    """Validates margin availability and enforces a free-margin reserve."""

    def __init__(self, free_margin_reserve_pct: float = 30.0) -> None:
        self.free_margin_reserve_pct = free_margin_reserve_pct

    @staticmethod
    def estimate_required_margin(
        volume: float,
        contract_size: float,
        price: float,
        leverage: float,
        contract_currency_rate: float = 1.0,
    ) -> float:
        """Estimate the margin required to open a position."""
        if volume <= 0 or contract_size <= 0 or price <= 0 or leverage <= 0:
            return 0.0
        notional = volume * contract_size * price * contract_currency_rate
        return notional / leverage

    def validate(
        self,
        equity: float,
        free_margin: float,
        required_margin: float,
    ) -> list[str]:
        """Return rejection reasons for margin availability."""
        reasons: list[str] = []
        if required_margin <= 0:
            return ["invalid_required_margin"]
        if required_margin > free_margin:
            reasons.append("insufficient_margin")
            return reasons
        reserve = equity * self.free_margin_reserve_pct / 100.0
        if (free_margin - required_margin) < reserve:
            reasons.append("free_margin_reserve_breach")
        return reasons
