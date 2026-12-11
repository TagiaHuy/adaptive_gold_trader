"""BacktestEngine - Deterministic, lookahead-safe historical simulation.

Processes candles chronologically, passes only completed history to the
signal function, simulates lifecycle via the SimulatedBroker and records
closed trades. No randomness is used, ensuring reproducibility.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.backtesting.simulated_broker import (
    BrokerPosition,
    ClosedTrade,
    SimulatedBroker,
)
from app.core.models import Candle, TradeDirection

SignalFn = Callable[[list[Candle]], "dict[str, Any] | None"]


class BacktestEngine:
    """Runs a signal function over historical candles."""

    def __init__(
        self,
        broker: SimulatedBroker,
        starting_balance: float = 10000.0,
        warmup: int = 30,
    ) -> None:
        self.broker = broker
        self.starting_balance = starting_balance
        self.balance = starting_balance
        self.warmup = warmup
        self._position: BrokerPosition | None = None
        self._ctx: dict[str, Any] = {}

    @property
    def final_balance(self) -> float:
        return self.balance

    def run(self, candles: list[Candle], signal_fn: SignalFn) -> list[dict[str, Any]]:
        """Run the backtest and return a list of closed-trade dicts."""
        self.balance = self.starting_balance
        self._position = None
        trades: list[dict[str, Any]] = []
        if len(candles) <= self.warmup:
            return trades

        for i in range(self.warmup, len(candles)):
            candle = candles[i]

            if self._position is not None:
                closed = self.broker.check_exit(self._position, candle)
                if closed is not None:
                    self._on_close(closed, trades)
                continue

            history = candles[: i + 1]  # completed candles only (no lookahead)
            signal = signal_fn(history)
            if not signal:
                continue
            direction = signal.get("direction")
            if direction not in (TradeDirection.BUY, TradeDirection.SELL):
                continue

            volume = float(signal.get("volume", 0.01))
            position, _reason = self.broker.open_market(
                direction,
                volume,
                candle.close,
                candle.timestamp,
                self.balance,
                signal.get("stop_loss"),
                signal.get("take_profit"),
            )
            if position is None:
                continue
            self._position = position
            self._ctx = {
                "regime": signal.get("regime"),
                "session": signal.get("session"),
                "strategy": signal.get("strategy"),
            }

        if self._position is not None:
            last = candles[-1]
            closed = self.broker.close_market(self._position, last.close, last.timestamp)
            self._on_close(closed, trades)

        return trades

    def _on_close(self, closed: ClosedTrade, trades: list[dict[str, Any]]) -> None:
        self.balance += closed.pnl
        trades.append(
            {
                "pnl": closed.pnl,
                "open_time": closed.open_time,
                "close_time": closed.close_time,
                "direction": closed.direction.value,
                "entry_price": closed.entry_price,
                "exit_price": closed.exit_price,
                "volume": closed.volume,
                "reason": closed.reason,
                "commission": closed.commission,
                "swap": closed.swap,
                "regime": self._ctx.get("regime"),
                "session": self._ctx.get("session"),
                "strategy": self._ctx.get("strategy"),
            }
        )
        self._position = None
