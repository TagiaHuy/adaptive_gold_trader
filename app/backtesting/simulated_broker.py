"""SimulatedBroker - Realistic offline broker for backtesting.

Simulates market orders with bid/ask spread, slippage, commission, swap,
stop-loss / take-profit execution and margin restrictions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.core.models import Candle, TradeDirection


@dataclass
class BrokerPosition:
    """An open simulated position."""

    ticket: str
    direction: TradeDirection
    volume: float
    entry_price: float
    open_time: datetime
    stop_loss: float | None = None
    take_profit: float | None = None


@dataclass
class ClosedTrade:
    """A closed simulated trade."""

    ticket: str
    direction: TradeDirection
    volume: float
    entry_price: float
    exit_price: float
    open_time: datetime
    close_time: datetime
    pnl: float
    commission: float
    swap: float
    reason: str


class SimulatedBroker:
    """Deterministic offline broker used by the backtest engine."""

    def __init__(
        self,
        spread: float = 0.2,
        slippage: float = 0.0,
        commission_per_lot: float = 0.0,
        swap_per_lot_per_day: float = 0.0,
        contract_size: float = 100.0,
        leverage: float = 100.0,
        min_volume: float = 0.01,
        max_volume: float = 100.0,
        volume_step: float = 0.01,
    ) -> None:
        self.spread = spread
        self.slippage = slippage
        self.commission_per_lot = commission_per_lot
        self.swap_per_lot_per_day = swap_per_lot_per_day
        self.contract_size = contract_size
        self.leverage = leverage
        self.min_volume = min_volume
        self.max_volume = max_volume
        self.volume_step = volume_step
        self._counter = 0

    def _validate_volume(self, volume: float) -> str | None:
        if volume < self.min_volume - 1e-12:
            return "volume_below_min"
        if volume > self.max_volume + 1e-12:
            return "volume_above_max"
        steps = round(volume / self.volume_step)
        if abs(steps * self.volume_step - volume) > 1e-9:
            return "volume_step_misaligned"
        return None

    def open_market(
        self,
        direction: TradeDirection,
        volume: float,
        mid_price: float,
        open_time: datetime,
        balance: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> tuple[BrokerPosition | None, str | None]:
        """Open a market position; returns (position, reject_reason)."""
        reason = self._validate_volume(volume)
        if reason:
            return None, reason
        if mid_price <= 0:
            return None, "invalid_price"

        half = self.spread / 2.0
        if direction == TradeDirection.BUY:
            entry = mid_price + half + self.slippage
        else:
            entry = mid_price - half - self.slippage
        entry = round(entry, 5)

        required_margin = volume * self.contract_size * entry / self.leverage
        if required_margin > balance:
            return None, "insufficient_margin"

        self._counter += 1
        position = BrokerPosition(
            ticket=f"bt-{self._counter}",
            direction=direction,
            volume=volume,
            entry_price=entry,
            open_time=open_time,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )
        return position, None

    def _pnl(self, position: BrokerPosition, exit_price: float,
             close_time: datetime) -> ClosedTrade:
        sign = 1.0 if position.direction == TradeDirection.BUY else -1.0
        raw = (exit_price - position.entry_price) * sign * position.volume * self.contract_size
        commission = position.volume * self.commission_per_lot
        days = max(0.0, (close_time - position.open_time).total_seconds() / 86400.0)
        swap = position.volume * self.swap_per_lot_per_day * days
        return ClosedTrade(
            ticket=position.ticket,
            direction=position.direction,
            volume=position.volume,
            entry_price=position.entry_price,
            exit_price=round(exit_price, 5),
            open_time=position.open_time,
            close_time=close_time,
            pnl=round(raw - commission - swap, 4),
            commission=round(commission, 4),
            swap=round(swap, 4),
            reason="",
        )

    def check_exit(self, position: BrokerPosition, candle: Candle) -> ClosedTrade | None:
        """Return a closed trade if SL/TP is hit within this candle."""
        sl, tp = position.stop_loss, position.take_profit
        if position.direction == TradeDirection.BUY:
            if sl is not None and candle.low <= sl:
                trade = self._pnl(position, sl, candle.timestamp)
                trade.reason = "sl"
                return trade
            if tp is not None and candle.high >= tp:
                trade = self._pnl(position, tp, candle.timestamp)
                trade.reason = "tp"
                return trade
        else:
            if sl is not None and candle.high >= sl:
                trade = self._pnl(position, sl, candle.timestamp)
                trade.reason = "sl"
                return trade
            if tp is not None and candle.low <= tp:
                trade = self._pnl(position, tp, candle.timestamp)
                trade.reason = "tp"
                return trade
        return None

    def close_market(
        self, position: BrokerPosition, price: float, close_time: datetime
    ) -> ClosedTrade:
        """Close a position at a given price."""
        trade = self._pnl(position, price, close_time)
        trade.reason = "close"
        return trade
