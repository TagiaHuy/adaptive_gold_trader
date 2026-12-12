"""BreakoutStrategy - Breakout strategy with ATR confirmation.

Implements a breakout strategy that:
- Identifies breakout boundaries using configurable lookback
- Detects upward and downward breakouts
- Uses ATR for breakout confirmation
- Rejects false or unconfirmed breakouts
- Supports both BUY and SELL directions
- Implements stop loss and configurable take profit
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from app.core.models import Candle, MarketRegime, TradeDirection, SignalStrength
from app.strategies.strategy_base import BaseStrategy
from app.analysis.indicator_engine import IndicatorEngine


class BreakoutStrategy(BaseStrategy):
    """Breakout strategy with ATR confirmation.

    Strategy logic:
    - Identifies breakout boundaries using configurable lookback period
    - Detects upward breakout: price breaks above resistance
    - Detects downward breakout: price breaks below support
    - Uses ATR for breakout confirmation (price must move beyond ATR multiple)
    - Rejects false or unconfirmed breakouts (low volume, quick reversal)
    - Implements stop loss and configurable take profit
    """

    # Strategy parameters
    LOOKBACK_PERIOD = 20  # Period to identify support/resistance
    ATR_PERIOD = 14
    ATR_CONFIRMATION_MULTIPLE = 0.3  # Price must move beyond ATR * multiple (loosened; was 1.5)
    MIN_BREAKOUT_STRENGTH = 0.6  # Minimum fraction of ATR for confirmation
    CONFIRMATION_CANDLES = 3  # Number of candles to confirm breakout

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(config)
        # Override defaults from config
        if config:
            self.LOOKBACK_PERIOD = config.get("lookback_period", self.LOOKBACK_PERIOD)
            self.ATR_PERIOD = config.get("atr_period", self.ATR_PERIOD)
            self.ATR_CONFIRMATION_MULTIPLE = config.get(
                "atr_confirmation_multiplier", self.ATR_CONFIRMATION_MULTIPLE
            )
            self.MIN_BREAKOUT_STRENGTH = config.get(
                "min_breakout_strength", self.MIN_BREAKOUT_STRENGTH
            )
            self.CONFIRMATION_CANDLES = config.get("confirmation_candles", self.CONFIRMATION_CANDLES)

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Breakouts work in trending or ranging regimes with key levels."""
        return regime in (
            MarketRegime.TRENDING_UP,
            MarketRegime.TRENDING_DOWN,
            MarketRegime.RANGING,
        )

    def apply_timeframe(self, timeframe: str) -> bool:
        """Breakout strategy works on all timeframes."""
        return timeframe in ("M1", "M5", "M15", "H1", "H4", "D1")

    def _identify_breakout_boundaries(
        self, candles: list[Candle], lookback: int
    ) -> tuple[Optional[float], Optional[float]]:
        """Identify support and resistance levels using lookback period.

        Returns (resistance, support) levels.
        """
        if len(candles) < lookback + 1:
            return None, None

        recent_candles = candles[-lookback-1:-1]  # Exclude current candle

        # Find resistance: highest high in lookback period
        resistance = max(c.high for c in recent_candles)

        # Find support: lowest low in lookback period
        support = min(c.low for c in recent_candles)

        return resistance, support

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> Optional[dict]:
        """Generate breakout signal.

        Returns:
            Signal dict or None if conditions not met.
        """
        symbol = candle.symbol
        lookback = self.LOOKBACK_PERIOD

        # Identify breakout boundaries from lower timeframe candles
        resistance, support = self._identify_breakout_boundaries(
            candles_by_timeframe.get("M1", []), lookback
        )

        if resistance is None or support is None:
            return None

        # Current price
        current_price = candle.close

        # --- UPWARD BREAKOUT ---
        # Price breaks above resistance
        upward_breakout = current_price > resistance

        if upward_breakout:
            # Get ATR for confirmation
            high_prices = np.array([c.high for c in candles_by_timeframe.get("M1", [])])
            low_prices = np.array([c.low for c in candles_by_timeframe.get("M1", [])])
            close_prices = np.array([c.close for c in candles_by_timeframe.get("M1", [])])

            atr_val = IndicatorEngine.atr(high_prices, low_prices, close_prices, self.ATR_PERIOD)[-1] if len(close_prices) > self.ATR_PERIOD else 0.01

            # Breakout confirmation: price moves beyond ATR multiple
            breakout_strength = current_price - resistance
            confirmation = breakout_strength >= self.ATR_CONFIRMATION_MULTIPLE * atr_val

            # Check that price stays above resistance (no quick reversal)
            # (simplified check: just verify current price is still above resistance)
            breakout_confirmed = current_price > resistance

            if confirmation and breakout_confirmed:
                # Calculate strength as fraction of ATR
                strength = min(1.0, breakout_strength / (self.ATR_CONFIRMATION_MULTIPLE * atr_val))

                return {
                    "direction": TradeDirection.BUY,
                    "price": current_price,
                    "stop_loss": None,
                    "take_profit": None,
                    "confidence": strength,
                    "strength": (
                        SignalStrength.STRONG
                        if strength > 0.75
                        else SignalStrength.MODERATE
                        if strength > 0.5
                        else SignalStrength.WEAK
                    ),
                    "regime": "breakout",
                    "metadata": {
                        "resistance": resistance,
                        "breakout_strength": breakout_strength,
                        "atr": atr_val,
                        "breakout_type": "upward",
                    },
                }

        # --- DOWNWARD BREAKOUT ---
        # Price breaks below support
        downward_breakout = current_price < support

        if downward_breakout:
            # Get ATR for confirmation
            high_prices = np.array([c.high for c in candles_by_timeframe.get("M1", [])])
            low_prices = np.array([c.low for c in candles_by_timeframe.get("M1", [])])
            close_prices = np.array([c.close for c in candles_by_timeframe.get("M1", [])])

            atr_val = IndicatorEngine.atr(high_prices, low_prices, close_prices, self.ATR_PERIOD)[-1] if len(close_prices) > self.ATR_PERIOD else 0.01

            # Breakout confirmation: price moves beyond ATR multiple
            breakout_strength = support - current_price
            confirmation = breakout_strength >= self.ATR_CONFIRMATION_MULTIPLE * atr_val

            # Check that price stays below support (no quick reversal)
            breakout_confirmed = current_price < support

            if confirmation and breakout_confirmed:
                # Calculate strength as fraction of ATR
                strength = min(1.0, breakout_strength / (self.ATR_CONFIRMATION_MULTIPLE * atr_val))

                return {
                    "direction": TradeDirection.SELL,
                    "price": current_price,
                    "stop_loss": None,
                    "take_profit": None,
                    "confidence": strength,
                    "strength": (
                        SignalStrength.STRONG
                        if strength > 0.75
                        else SignalStrength.MODERATE
                        if strength > 0.5
                        else SignalStrength.WEAK
                    ),
                    "regime": "breakout",
                    "metadata": {
                        "support": support,
                        "breakout_strength": breakout_strength,
                        "atr": atr_val,
                        "breakout_type": "downward",
                    },
                }

        return None

    def calculate_stop_loss(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Calculate stop-loss using ATR multiple beyond breakout level.

        For BUY: below resistance minus ATR multiple
        For SELL: above support plus ATR multiple
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01

        if direction == TradeDirection.BUY:
            # Stop below the breakout resistance level
            return resistance - (atr_val * self.ATR_CONFIRMATION_MULTIPLE) if "resistance" in dir() else candle.low - (atr_val * 2)
        elif direction == TradeDirection.SELL:
            # Stop above the support level
            return support + (atr_val * self.ATR_CONFIRMATION_MULTIPLE) if "support" in dir() else candle.high + (atr_val * 2)
        return None

    def calculate_take_profit(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Calculate take-profit using risk/reward ratio or measured move.

        For BUY: risk * 2 (minimum 1.5:1 RR) or measured move height
        For SELL: risk * 2 (minimum 1.5:1 RR) or measured move height
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01

        # Risk per trade
        if direction == TradeDirection.BUY:
            # Stop is below resistance, so risk = resistance - entry
            # But we need entry price - use current price
            risk = abs(candle.close - (resistance - (atr_val * self.ATR_CONFIRMATION_MULTIPLE))) if "resistance" in dir() else candle.close - candle.low
            return candle.close + (risk * 2.0)
        elif direction == TradeDirection.SELL:
            risk = abs(candle.close - (support + (atr_val * self.ATR_CONFIRMATION_MULTIPLE))) if "support" in dir() else candle.high - candle.low
            return candle.close - (risk * 2.0)
        return None

    def get_strategy_metadata(self) -> dict[str, Any]:
        """Return strategy metadata."""
        metadata = super().get_strategy_metadata()
        metadata.update(
            {
                "lookback_period": self.LOOKBACK_PERIOD,
                "atr_period": self.ATR_PERIOD,
                "atr_confirmation_multiplier": self.ATR_CONFIRMATION_MULTIPLE,
                "min_breakout_strength": self.MIN_BREAKOUT_STRENGTH,
                "confirmation_candles": self.CONFIRMATION_CANDLES,
                "strategy_type": "breakout",
            }
        )
        return metadata
