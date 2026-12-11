"""CircuitBreaker - Account-protection circuit breaker.

Tracks daily starting equity and equity high-water mark, computes daily loss
and maximum drawdown, enforces daily-loss / drawdown / daily-trade limits,
activates an emergency stop, blocks new entries and requires an authorized
reset.
"""

from __future__ import annotations


class CircuitBreakerError(ValueError):
    """Raised when the circuit breaker receives invalid input."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"invalid circuit-breaker input: {detail}")


class CircuitBreaker:
    """Enforces account-level protective limits."""

    def __init__(
        self,
        daily_loss_limit_pct: float = 1.0,
        max_drawdown_pct: float = 5.0,
        max_daily_trades: int = 10,
        require_authorized_reset: bool = True,
    ) -> None:
        self.daily_loss_limit_pct = daily_loss_limit_pct
        self.max_drawdown_pct = max_drawdown_pct
        self.max_daily_trades = max_daily_trades
        self.require_authorized_reset = require_authorized_reset
        self._day_start_equity: float | None = None
        self._high_water_mark: float | None = None
        self._daily_trades = 0
        self._tripped = False
        self._trip_reason: str | None = None

    @property
    def tripped(self) -> bool:
        return self._tripped

    @property
    def trip_reason(self) -> str | None:
        return self._trip_reason

    @property
    def block_new_entries(self) -> bool:
        return self._tripped

    @property
    def daily_trades(self) -> int:
        return self._daily_trades

    def start_day(self, equity: float) -> None:
        """Reset per-day counters at the start of a trading day."""
        if equity <= 0:
            raise CircuitBreakerError("equity must be positive")  # noqa: TRY003
        self._day_start_equity = equity
        if self._high_water_mark is None:
            self._high_water_mark = equity
        else:
            self._high_water_mark = max(self._high_water_mark, equity)
        self._daily_trades = 0

    def daily_loss_pct(self, equity: float) -> float:
        if not self._day_start_equity or self._day_start_equity <= 0:
            return 0.0
        if equity >= self._day_start_equity:
            return 0.0
        return (self._day_start_equity - equity) / self._day_start_equity * 100.0

    def drawdown_pct(self, equity: float) -> float:
        if not self._high_water_mark or self._high_water_mark <= 0:
            return 0.0
        if equity >= self._high_water_mark:
            return 0.0
        return (self._high_water_mark - equity) / self._high_water_mark * 100.0

    def evaluate(self, equity: float) -> list[str]:
        """Update state from current equity and return any active trip reasons."""
        if self._high_water_mark is None:
            self._high_water_mark = equity
        self._high_water_mark = max(self._high_water_mark, equity)

        if self.daily_loss_pct(equity) >= self.daily_loss_limit_pct:
            self.trip("daily_loss_limit")
        if self.drawdown_pct(equity) >= self.max_drawdown_pct:
            self.trip("max_drawdown")
        return [self._trip_reason] if self._tripped and self._trip_reason else []

    def record_trade(self) -> None:
        """Record one trade against the daily limit."""
        self._daily_trades += 1
        if self._daily_trades > self.max_daily_trades:
            self.trip("max_daily_trades")

    def trip(self, reason: str) -> None:
        self._tripped = True
        self._trip_reason = reason

    def emergency_stop(self, reason: str = "emergency_stop") -> None:
        self.trip(reason)

    def reset(self, authorized: bool = False) -> bool:
        """Reset the breaker; returns True on success."""
        if self.require_authorized_reset and not authorized:
            return False
        self._tripped = False
        self._trip_reason = None
        return True
