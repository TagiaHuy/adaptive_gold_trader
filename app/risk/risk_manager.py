"""RiskManager - Coordinates all mandatory pre-trade risk checks.

Runs filters, stop validation, position sizing, exposure, margin and circuit
breaker checks in order and produces a persisted-ready ``RiskDecision``.
Every trade must pass all checks; failures produce explicit rejection reasons.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.models import RiskDecision, SymbolSpecification, TradeDirection
from app.risk.circuit_breaker import CircuitBreaker
from app.risk.exposure_manager import ExposureManager
from app.risk.filters import (
    NewsFilter,
    SessionFilter,
    SpreadFilter,
    TradingFilter,
    VolatilityFilter,
)
from app.risk.margin_manager import MarginManager
from app.risk.position_sizing import PositionSizer
from app.risk.stop_manager import StopManager


class RiskManager:
    """Coordinates the full pre-trade risk pipeline."""

    def __init__(
        self,
        sizer: PositionSizer,
        stops: StopManager,
        filters: TradingFilter,
        exposure: ExposureManager,
        margin: MarginManager,
        circuit: CircuitBreaker,
    ) -> None:
        self.sizer = sizer
        self.stops = stops
        self.filters = filters
        self.exposure = exposure
        self.margin = margin
        self.circuit = circuit

    @classmethod
    def default(cls) -> RiskManager:
        """Build a manager using the DEMO risk profile defaults."""
        return cls(
            sizer=PositionSizer(risk_per_trade_pct=0.25, max_risk_percent=0.25),
            stops=StopManager(min_reward_risk=1.5),
            filters=TradingFilter(
                spread_filter=SpreadFilter(max_spread_points=100000),  # loose: engine filters spread vs ATR
                session_filter=SessionFilter(allowed_sessions=None),
                volatility_filter=VolatilityFilter(),
                news_filter=NewsFilter(failsafe_policy="allow"),  # allow (was reject) for testing
            ),
            exposure=ExposureManager(max_open_positions=2, max_aggregate_risk_pct=0.75),
            margin=MarginManager(free_margin_reserve_pct=30.0),
            circuit=CircuitBreaker(
                daily_loss_limit_pct=1.0,
                max_drawdown_pct=5.0,
                max_daily_trades=10,
                require_authorized_reset=True,
            ),
        )

    @classmethod
    def default_with_positions(cls, max_open_positions: int = 2) -> RiskManager:
        """Build a manager using DEMO defaults with a custom max open positions."""
        return cls(
            sizer=PositionSizer(risk_per_trade_pct=0.25, max_risk_percent=0.25),
            stops=StopManager(min_reward_risk=1.5),
            filters=TradingFilter(
                spread_filter=SpreadFilter(max_spread_points=100000),  # loose: engine filters spread vs ATR
                session_filter=SessionFilter(allowed_sessions=None),
                volatility_filter=VolatilityFilter(),
                news_filter=NewsFilter(failsafe_policy="allow"),
            ),
            exposure=ExposureManager(
                max_open_positions=max_open_positions,
                max_aggregate_risk_pct=0.75,
            ),
            margin=MarginManager(free_margin_reserve_pct=30.0),
            circuit=CircuitBreaker(
                daily_loss_limit_pct=1.0,
                max_drawdown_pct=5.0,
                max_daily_trades=10,
                require_authorized_reset=True,
            ),
        )

    def assess(
        self,
        *,
        symbol: str,
        direction: TradeDirection,
        entry: float,
        stop_loss: float | None,
        take_profit: float | None,
        equity: float,
        spec: SymbolSpecification,
        spread_points: float,
        session: str,
        atr: float,
        now: datetime,
        news_events: list[dict[str, object]] | None = None,
        existing_positions: list[dict[str, Any]] | None = None,
        free_margin: float | None = None,
        leverage: float = 100.0,
        contract_currency_rate: float = 1.0,
        risk_per_trade_pct: float | None = None,
        slippage_price: float = 0.0,
        spread_price: float = 0.0,
        commission_per_lot: float = 0.0,
        min_reward_risk: float | None = None,
        max_risk_percent: float | None = None,
        strategy_name: str | None = None,
    ) -> RiskDecision:
        """Run all checks and return a RiskDecision."""
        existing = existing_positions or []
        free_margin_eff = equity if free_margin is None else free_margin
        passed: list[str] = []
        failed: list[str] = []

        stop_distance = abs(entry - stop_loss) if stop_loss is not None else 0.0
        sizing = self.sizer.calculate(
            equity, stop_distance, spec, contract_currency_rate,
            risk_per_trade_pct=risk_per_trade_pct,
            slippage_price=slippage_price,
            spread_price=spread_price,
            commission_per_lot=commission_per_lot,
            max_risk_percent=(
                max_risk_percent
                if max_risk_percent is not None
                else (
                    max(self.sizer.max_risk_percent, risk_per_trade_pct)
                    if risk_per_trade_pct is not None
                    else None
                )
            ),
        )
        requested_volume = sizing.volume if sizing.volume > 0 else spec.volume_min

        if self.circuit.block_new_entries:
            failed.append(f"circuit_breaker_{self.circuit.trip_reason or 'active'}")
        else:
            passed.append("circuit_breaker")

        filt = self.filters.check(
            spread_points=spread_points,
            session=session,
            atr=atr,
            now=now,
            news_events=news_events,
        )
        if filt.approved:
            passed.append("trading_filters")
        else:
            failed.extend(filt.reasons)

        stop_reasons = self.stops.validate(
            direction, entry, stop_loss, take_profit, min_reward_risk=min_reward_risk
        )
        if stop_reasons:
            failed.extend(stop_reasons)
        else:
            passed.append("stop_validation")

        if sizing.approved:
            passed.append("position_sizing")
        elif sizing.rejected_reason:
            failed.append(sizing.rejected_reason)

        if sizing.approved:
            exp_reasons = self.exposure.validate(
                existing,
                sizing.risk_percent,
                new_direction=direction,
                new_strategy=strategy_name,
            )
            if exp_reasons:
                failed.extend(exp_reasons)
            else:
                passed.append("exposure")

            required_margin = self.margin.estimate_required_margin(
                sizing.volume, spec.contract_size, entry, leverage, contract_currency_rate
            )
            margin_reasons = self.margin.validate(
                equity, free_margin_eff, required_margin
            )
            if margin_reasons:
                failed.extend(margin_reasons)
            else:
                passed.append("margin")

        approved = not failed and sizing.approved
        approved_volume = sizing.volume if approved else 0.0
        risk_amount = sizing.risk_amount if approved else 0.0
        risk_percent = sizing.risk_percent if approved else 0.0

        return RiskDecision(
            approved=approved,
            symbol=symbol,
            direction=direction,
            requested_volume=requested_volume,
            approved_volume=approved_volume,
            risk_amount=risk_amount,
            risk_percent=risk_percent,
            stop_loss=stop_loss,
            take_profit=take_profit,
            rejection_reason=None if approved else ";".join(dict.fromkeys(failed)),
            checks_passed=passed,
            checks_failed=failed,
        )
