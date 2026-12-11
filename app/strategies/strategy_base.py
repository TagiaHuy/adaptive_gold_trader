"""BaseStrategy - Base class for all trading strategies.

Defines the strategy interface including initialization, configuration loading,
regime/timeframe applicability, signal generation, and stop-loss/take-profit
calculation interfaces.
"""

from __future__ import annotations

from typing import Any

from app.core.models import (
    Candle,
    MarketRegime,
    TradeDirection,
)


class BaseStrategy:
    """Base class for all trading strategies.

    All strategies must implement:
    - Initialization with configuration
    - Regime applicability
    - Timeframe applicability
    - Signal generation
    - Stop-loss and take-profit calculation

    Strategies should return no signal (None) under unsuitable conditions.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """Initialize strategy with optional configuration.

        Args:
            config: Strategy-specific configuration parameters.
        """
        self.config = config or {}
        self.name = self.__class__.__name__
        self.enabled = True

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Check if this strategy is applicable to the given market regime.

        Args:
            regime: The detected market regime.

        Returns:
            True if the strategy can operate in this regime.
        """
        return True

    def apply_timeframe(self, timeframe: str) -> bool:
        """Check if this strategy is applicable to the given timeframe.

        Args:
            timeframe: The timeframe string (e.g., 'M1', 'H1', 'D1').

        Returns:
            True if the strategy can operate on this timeframe.
        """
        return True

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> dict[str, Any] | None:
        """Generate a trading signal for the given candle.

        Args:
            candle: The current candle.
            candles_by_timeframe: Dictionary of candles by timeframe.
            data_provider: Market data provider instance.

        Returns:
            Optional dictionary with signal details, or None if no signal.
            If not None, should contain: 'direction', 'price', 'stop_loss',
            'take_profit', 'confidence', 'strength', and any strategy-specific
            metadata.
        """
        return None

    def calculate_stop_loss(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> float | None:
        """Calculate stop-loss price for a given direction.

        Args:
            candle: The entry candle.
            direction: Trade direction (BUY or SELL).
            data_provider: Market data provider instance.

        Returns:
            Stop-loss price, or None if not applicable.
        """
        return None

    def calculate_take_profit(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> float | None:
        """Calculate take-profit price for a given direction.

        Args:
            candle: The entry candle.
            direction: Trade direction (BUY or SELL).
            data_provider: Market data provider instance.

        Returns:
            Take-profit price, or None if not applicable.
        """
        return None

    def get_strategy_metadata(self) -> dict[str, Any]:
        """Return strategy metadata for configuration and display.

        Returns:
            Dictionary with strategy information.
        """
        return {
            "name": self.name,
            "version": "1.0",
            "author": "Adaptive Gold Trader",
            "description": self.__class__.__doc__ or "",
        }


# ---------------------------------------------------------------------------
# Strategy Registry - will be implemented separately
# ---------------------------------------------------------------------------

# Registry will hold all registered strategies and enable/dable them
# via configuration. Each strategy class should be registered by name.
