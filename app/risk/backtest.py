"""AdaptiveBacktester - deterministic offline replay of the adaptive framework.

Replays a signal function over historical candles using the *same* adaptive
stop planner and broker-aware position sizer as live trading, so risk
parameters (risk %, reward:risk, vol multipliers, slippage, commission) can be
backtested independently and compared across volatility regimes.
"""

from __future__ import annotations

from typing import Any

from app.backtesting.simulated_broker import ClosedTrade, SimulatedBroker
from app.core.models import Candle, SymbolSpecification, TradeDirection
from app.risk.adaptive import AdaptiveStopPlanner, atr_and_percentile
from app.risk.position_sizing import PositionSizer

SignalFn = Any  # callable(list[Candle]) -> dict | None


def _to_record(closed: ClosedTrade, regime: str | None) -> dict[str, Any]:
    return {
        "pnl": closed.pnl,
        "volume": closed.volume,
        "entry_price": closed.entry_price,
        "exit_price": closed.exit_price,
        "open_time": closed.open_time,
        "close_time": closed.close_time,
        "direction": str(closed.direction.value),
        "reason": closed.reason,
        "regime": regime,
    }


def run_adaptive_backtest(
    candles: list[Candle],
    signal_fn: SignalFn,
    spec: SymbolSpecification,
    starting_equity: float,
    risk_params: dict[str, Any],
    *,
    broker_kwargs: dict[str, Any] | None = None,
    warmup: int = 30,
) -> list[dict[str, Any]]:
    """Run the adaptive framework over candles; returns closed-trade records.

    Each record carries a ``regime`` tag (low/normal/high) derived from the
    ATR percentile at entry, so ``PerformanceAnalyzer.by_regime`` can compare
    performance across volatility regimes.
    """
    risk_pct = float(risk_params.get("risk_per_trade_pct", 0.25))
    rr = float(risk_params.get("reward_risk_ratio", 1.5))
    broker = SimulatedBroker(**(broker_kwargs or {}))
    sizer = PositionSizer(risk_per_trade_pct=risk_pct, max_risk_percent=risk_pct)
    planner = AdaptiveStopPlanner(
        low_multiplier=float(risk_params.get("low_vol_mult", 0.75)),
        high_multiplier=float(risk_params.get("high_vol_mult", 1.35)),
        default_reward_risk=rr,
    )
    slippage_price = float(risk_params.get("slippage_points", 1.0)) * float(spec.point)

    equity = starting_equity
    position = None
    regime_by_ticket: dict[str, str] = {}
    trades: list[dict[str, Any]] = []

    for i in range(warmup, len(candles)):
        candle = candles[i]

        if position is not None:
            closed = broker.check_exit(position, candle)
            if closed is not None:
                equity += closed.pnl
                trades.append(_to_record(closed, regime_by_ticket.get(position.ticket)))
                position = None
            continue

        history = candles[: i + 1]
        signal = signal_fn(history)
        if not signal:
            continue
        direction = signal.get("direction")
        if direction not in (TradeDirection.BUY, TradeDirection.SELL):
            continue

        atr_result = atr_and_percentile(
            [c.high for c in history], [c.low for c in history], [c.close for c in history]
        )
        atr = atr_result[0] if atr_result else None
        if atr is None or atr <= 0:
            continue

        entry = candle.close
        plan = planner.plan(direction, entry, history, atr, rr, digits=spec.digits)
        if plan is None:
            continue

        sizing = sizer.calculate(
            equity,
            abs(entry - plan.stop_loss),
            spec,
            slippage_price=slippage_price,
            spread_price=broker.spread,
            commission_per_lot=float(risk_params.get("commission_per_lot", 0.0)),
        )
        if not sizing.approved:
            continue

        pos, _reason = broker.open_market(
            direction,
            sizing.volume,
            candle.close,
            candle.timestamp,
            equity,
            plan.stop_loss,
            plan.take_profit,
        )
        if pos is None:
            continue
        position = pos
        regime_by_ticket[pos.ticket] = plan.regime

    if position is not None:
        closed = broker.close_market(position, candles[-1].close, candles[-1].timestamp)
        equity += closed.pnl
        trades.append(_to_record(closed, regime_by_ticket.get(position.ticket)))

    return trades