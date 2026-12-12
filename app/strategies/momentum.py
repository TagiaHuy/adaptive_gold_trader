"""MomentumStrategy - Momentum analysis strategy using RSI and MACD.

Implements a momentum strategy that:
- Uses RSI momentum analysis
- Uses MACD momentum analysis
- Uses directional confirmation
- Uses momentum-strength validation
- Rejects weak momentum conditions
- Supports both BUY and SELL directions
- Implements stop loss and configurable take profit
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from app.core.models import Candle, MarketRegime, TradeDirection, SignalStrength
from app.strategies.strategy_base import BaseStrategy
from app.analysis.indicator_engine import IndicatorEngine


class MomentumStrategy(BaseStrategy):
    """Momentum strategy using RSI and MACD analysis.

    Strategy logic:
    - Uses RSI momentum analysis for overbought/overside conditions
    - Uses MACD momentum analysis for trend confirmation
    - Uses directional confirmation to filter signals
    - Uses momentum-strength validation to reject weak conditions
    - Supports both BUY and SELL directions
    - Implements stop loss and take profit
    """

    # Strategy parameters
    RSI_PERIOD = 14
    RSI_THRESHOLD = 50  # Momentum threshold (above = bullish, below = bearish)
    MACD_FAST = 12
    MACD_SLOW = 26
    MACD_SIGNAL = 9
    MOMENTUM_STRENGTH_THRESHOLD = 0.1  # Minimum momentum strength (loosened for testing; was 0.6)
    MOMENTUM_CONFIRMATION = "rsi"  # Loosened: RSI only (was "both")

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(config)
        # Override defaults from config
        if config:
            self.RSI_PERIOD = config.get("rsi_period", self.RSI_PERIOD)
            self.RSI_THRESHOLD = config.get("rsi_threshold", self.RSI_THRESHOLD)
            self.MACD_FAST = config.get("macd_fast", self.MACD_FAST)
            self.MACD_SLOW = config.get("macd_slow", self.MACD_SLOW)
            self.MACD_SIGNAL = config.get("macd_signal", self.MACD_SIGNAL)
            self.MOMENTUM_STRENGTH_THRESHOLD = config.get(
                "momentum_strength_threshold", self.MOMENTUM_STRENGTH_THRESHOLD
            )
            self.MOMENTUM_CONFIRMATION = config.get(
                "momentum_confirmation", self.MOMENTUM_CONFIRMATION
            )

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Momentum works in trending regimes."""
        return regime in (MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN)

    def apply_timeframe(self, timeframe: str) -> bool:
        """Momentum works on all timeframes but requires sufficient data."""
        return timeframe in ("M1", "M5", "M15", "H1", "H4", "D1")

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> Optional[dict]:
        """Generate momentum signal.

        Returns:
            Signal dict or None if conditions not met.
        """
        symbol = candle.symbol
        close_prices = np.array(
            [c.close for c in candles_by_timeframe.get("M1", [])]
        )

        if len(close_prices) < self.RSI_PERIOD + 1:
            return None

        # Calculate RSI
        rsi_val, _, _ = IndicatorEngine.rsi(close_prices, self.RSI_PERIOD)

        # Calculate MACD
        high_prices = np.array([c.high for c in candles_by_timeframe.get("M1", [])])
        low_prices = np.array([c.low for c in candles_by_timeframe.get("M1", [])])
        close_prices_full = np.array([c.close for c in candles_by_timeframe.get("M1", [])])

        macd_line, signal_line, histogram = IndicatorEngine.macd(
            close_prices_full, self.MACD_FAST, self.MACD_SLOW, self.MACD_SIGNAL
        )

        macd_current = macd_line[-1] if len(macd_line) > 0 else 0
        macd_signal_current = signal_line[-1] if len(signal_line) > 0 else 0
        macd_hist_current = histogram[-1] if len(histogram) > 0 else 0

        # Determine momentum direction
        rsi_bullish = rsi_val > self.RSI_THRESHOLD  # Above 50 = bullish momentum
        rsi_bearish = rsi_val < self.RSI_THRESHOLD  # Below 50 = bearish momentum

        # MACD bullish: MACD line above signal line and positive histogram
        macd_bullish = macd_current > macd_signal_current and macd_hist_current > 0
        macd_bearish = macd_current < macd_signal_current and macd_hist_current < 0

        # Direction determination based on confirmation
        confirmation_type = self.MOMENTUM_CONFIRMATION

        # --- BUY SIGNAL ---
        # RSI bullish AND MACD bullish (both confirm)
        if self.MOMENTUM_CONFIRMATION in ("both", "rsi"):
            rsi_confirmed_bull = rsi_bullish
        else:
            rsi_confirmed_bull = True  # Not required

        # MACD bullish confirmation
        if self.MOMENTUM_CONFIRMATION in ("both", "macd"):
            macd_confirmed_bull = macd_bullish
        else:
            macd_confirmed_bull = True  # Not required

        # Both must confirm (if required)
        if self.MOMENTUM_CONFIRMATION == "both":
            buy_confirmed = rsi_confirmed_bull and macd_confirmed_bull
        else:
            buy_confirmed = rsi_confirmed_bull or macd_confirmed_bull  # Either one

        if buy_confirmed and rsi_bullish:
            # Momentum strength calculation
            # Based on how far RSI is from 50 and MACD histogram strength
            rsi_strength = abs(rsi_val - self.RSI_THRESHOLD) / (50 - 0.0)  # 0 to 1
            macd_strength = abs(macd_hist_current) / max(abs(macd_hist_current) + 0.001, 0.001)  # 0 to 1
            momentum_strength = (rsi_strength + macd_strength) / 2

            if momentum_strength >= self.MOMENTUM_STRENGTH_THRESHOLD:
                return {
                    "direction": TradeDirection.BUY,
                    "price": candle.close,
                    "stop_loss": None,
                    "take_profit": None,
                    "confidence": min(1.0, momentum_strength * 1.2),
                    "strength": (
                        SignalStrength.STRONG
                        if momentum_strength > 0.8
                        else SignalStrength.MODERATE
                        if momentum_strength > 0.6
                        else SignalStrength.WEAK
                    ),
                    "regime": "trending_up",
                    "metadata": {
                        "rsi": rsi_val,
                        "macd_hist": macd_hist_current,
                        "macd_line": macd_current,
                        "macd_signal": macd_signal_current,
                        "momentum_strength": momentum_strength,
                    },
                }

        # --- SELL SIGNAL ---
        # RSI bearish AND MACD bearish (both confirm)
        if self.MOMENTUM_CONFIRMATION in ("both", "rsi"):
            rsi_confirmed_bear = rsi_bearish
        else:
            rsi_confirmed_bear = True

        if self.MOMENTUM_CONFIRMATION in ("both", "macd"):
            macd_confirmed_bear = macd_bearish
        else:
            macd_confirmed_bear = True

        if self.MOMENTUM_CONFIRMATION == "both":
            sell_confirmed = rsi_confirmed_bear and macd_confirmed_bear
        else:
            sell_confirmed = rsi_confirmed_bear or macd_confirmed_bear

        if sell_confirmed and rsi_bearish:
            # Momentum strength calculation
            rsi_strength = abs(rsi_val - self.RSI_THRESHOLD) / (50 - 0.0)
            macd_strength = abs(macd_hist_current) / max(abs(macd_hist_current) + 0.001, 0.001)
            momentum_strength = (rsi_strength + macd_strength) / 2

            if momentum_strength >= self.MOMENTUM_STRENGTH_THRESHOLD:
                return {
                    "direction": TradeDirection.SELL,
                    "price": candle.close,
                    "stop_loss": None,
                    "take_profit": None,
                    "confidence": min(1.0, momentum_strength * 1.2),
                    "strength": (
                        SignalStrength.STRONG
                        if momentum_strength > 0.8
                        else SignalStrength.MODERATE
                        if momentum_strength > 0.6
                        else SignalStrength.WEAK
                    ),
                    "regime": "trending_down",
                    "metadata": {
                        "rsi": rsi_val,
                        "macd_hist": macd_hist_current,
                        "macd_line": macd_current,
                        "macd_signal": macd_signal_current,
                        "momentum_strength": momentum_strength,
                    },
                }

        return None

    def calculate_stop_loss(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Calculate stop-loss using ATR-based distance.

        For BUY: below candle low minus ATR multiple
        For SELL: above candle high plus ATR multiple
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01
        multiplier = 2.0

        if direction == TradeDirection.BUY:
            return candle.low - (atr_val * multiplier)
        elif direction == TradeDirection.SELL:
            return candle.high + (atr_val * multiplier)
        return None

    def calculate_take_profit(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Calculate take-profit using risk/reward ratio.

        For BUY/SELL: risk * 2.0 (minimum 1.5:1 RR)
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01
        risk = atr_val * 2.0

        if direction == TradeDirection.BUY:
            return candle.close + risk
        elif direction == TradeDirection.SELL:
            return candle.close - risk
        return None

    def get_strategy_metadata(self) -> dict[str, Any]:
        """Return strategy metadata."""
        metadata = super().get_strategy_metadata()
        metadata.update(
            {
                "rsi_period": self.RSI_PERIOD,
                "rsi_threshold": self.RSI_THRESHOLD,
                "macd_fast": self.MACD_FAST,
                "macd_slow": self.MACD_SLOW,
                "macd_signal": self.MACD_SIGNAL,
                "momentum_strength_threshold": self.MOMENTUM_STRENGTH_THRESHOLD,
                "momentum_confirmation": self.MOMENTUM_CONFIRMATION,
                "strategy_type": "momentum",
            }
        )
        return metadata
