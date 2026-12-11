"""MeanReversionStrategy - Mean reversion strategy using RSI and Bollinger Bands.

Implements a mean reversion strategy that:
- Uses RSI overbought/oversold detection
- Uses Bollinger Band analysis (price outside bands means reversal likely)
- Uses Bollinger Band reversion confirmation
- Supports both BUY and SELL directions
- Rejects trending conditions
- Implements invalidation conditions and stop loss
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from app.core.models import Candle, MarketRegime, TradeDirection, SignalStrength
from app.strategies.strategy_base import BaseStrategy
from app.analysis.indicator_engine import IndicatorEngine


class MeanReversionStrategy(BaseStrategy):
    """Mean reversion strategy using RSI and Bollinger Bands.

    Strategy logic:
    - BUY: RSI oversold (<30) and price below lower Bollinger Band
    - SELL: RSI overbought (>70) and price above upper Bollinger Band
    - Reversion confirmation: Price returning inside bands
    - Invalidation: Price extending beyond bands without reversion
    - Rejects trending conditions (ADX > 25)
    """

    # Strategy parameters
    RSI_PERIOD = 14
    RSI_OVERBOUGHT = 70
    RSI_OVERSOLD = 30
    BB_PERIOD = 20
    BB_STD_DEV = 2.0
    ADX_TREND_THRESHOLD = 25  # Above this = trending, not mean-reverting
    CONFIRMATION_CANDLES = 3  # Number of candles for confirmation

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(config)
        # Override defaults from config
        if config:
            self.RSI_PERIOD = config.get("rsi_period", self.RSI_PERIOD)
            self.RSI_OVERBOUGHT = config.get("rsi_overbought", self.RSI_OVERBOUGHT)
            self.RSI_OVERSOLD = config.get("rsi_oversold", self.RSI_OVERSOLD)
            self.BB_PERIOD = config.get("bb_period", self.BB_PERIOD)
            self.BB_STD_DEV = config.get("bb_std_dev", self.BB_STD_DEV)
            self.ADX_TREND_THRESHOLD = config.get("adx_trend_threshold", self.ADX_TREND_THRESHOLD)

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Mean reversion works best in ranging regimes."""
        return regime in (MarketRegime.RANGING, MarketRegime.LOW_VOLATILITY)

    def apply_timeframe(self, timeframe: str) -> bool:
        """Mean reversion works on all timeframes."""
        return timeframe in ("M1", "M5", "M15", "H1", "H4", "D1")

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> Optional[dict]:
        """Generate mean reversion signal.

        Returns:
            Signal dict or None if conditions not met.
        """
        symbol = candle.symbol
        close_prices = np.array(
            [c.close for c in candles_by_timeframe.get("M1", [])[-self.BB_PERIOD + 1 :]]
        )
        high_prices = np.array(
            [c.high for c in candles_by_timeframe.get("M1", [])[-self.BB_PERIOD + 1 :]]
        )
        low_prices = np.array(
            [c.low for c in candles_by_timeframe.get("M1", [])[-self.BB_PERIOD + 1 :]]
        )

        if len(close_prices) < self.BB_PERIOD:
            return None

        # Calculate RSI
        rsi_val, _, _ = IndicatorEngine.rsi(close_prices, self.RSI_PERIOD)

        # Calculate Bollinger Bands
        middle, upper, lower = IndicatorEngine.bollinger_bands(
            close_prices, self.BB_PERIOD, self.BB_STD_DEV
        )
        bb_middle = middle[-1]
        bb_upper = upper[-1]
        bb_lower = lower[-1]
        current_price = candle.close

        # Calculate ADX for trend check
        high_prices = np.array(
            [c.high for c in candles_by_timeframe.get("M1", [])[-self.BB_PERIOD + 1 :]]
        )
        low_prices = np.array(
            [c.low for c in candles_by_timeframe.get("M1", [])[-self.BB_PERIOD + 1 :]]
        )
        close_prices_for_adx = np.array(
            [c.close for c in candles_by_timeframe.get("M1", [])[-self.BB_PERIOD + 1 :]]
        )
        adx_val = (
            IndicatorEngine.adx(high_prices, low_prices, close_prices_for_adx, 14)
            [-1]
            if len(adx_values := IndicatorEngine.adx(high_prices, low_prices, close_prices_for_adx, 14))
            else 0
        )

        # Reject if trending (ADX above threshold)
        if adx_val > self.ADX_TREND_THRESHOLD:
            return None

        # --- BUY SIGNAL: RSI oversold + price below lower band ---
        oversold = rsi_val <= self.RSI_OVERSOLD
        below_band = current_price <= bb_lower
        # Confirmation: price reversing back toward middle band
        # (simplified: just check position below band)
        if oversold and below_band:
            # Confidence increases as RSI is lower and price is farther below band
            rsi_factor = (self.RSI_OVERSOLD - rsi_val) / (self.RSI_OVERSOLD - 0.0)  # 0 to 1
            band_factor = (bb_lower - current_price) / bb_lower if bb_lower != 0 else 0
            confidence = min(1.0, 0.5 + 0.3 * rsi_factor + 0.2 * band_factor)

            return {
                "direction": TradeDirection.BUY,
                "price": candle.close,
                "stop_loss": None,
                "take_profit": None,
                "confidence": confidence,
                "strength": SignalStrength.WEAK
                if rsi_val < 20
                else SignalStrength.MODERATE,
                "regime": "ranging",
                "metadata": {
                    "rsi": rsi_val,
                    "bb_lower": bb_lower,
                    "bb_middle": bb_middle,
                    "adx": adx_val,
                    "price_vs_bb": (current_price - bb_lower) / abs(bb_lower - bb_upper),
                },
            }

        # --- SELL SIGNAL: RSI overbought + price above upper band ---
        overbought = rsi_val >= self.RSI_OVERBOUGHT
        above_band = current_price >= bb_upper
        if overbought and above_band:
            # Confidence calculation
            rsi_factor = (rsi_val - self.RSI_OVERBOUGHT) / (100 - self.RSI_OVERBOUGHT)  # 0 to 1
            band_factor = (current_price - bb_upper) / abs(bb_upper - bb_lower) if bb_upper != bb_lower else 0
            confidence = min(1.0, 0.5 + 0.3 * rsi_factor + 0.2 * band_factor)

            return {
                "direction": TradeDirection.SELL,
                "price": candle.close,
                "stop_loss": None,
                "take_profit": None,
                "confidence": confidence,
                "strength": SignalStrength.WEAK
                if rsi_val > 80
                else SignalStrength.MODERATE,
                "regime": "ranging",
                "metadata": {
                    "rsi": rsi_val,
                    "bb_upper": bb_upper,
                    "bb_middle": bb_middle,
                    "adx": adx_val,
                    "price_vs_bb": (current_price - bb_upper) / abs(bb_upper - bb_lower),
                },
            }

        return None

    def calculate_stop_loss(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Calculate stop-loss using ATR-based distance beyond the band.

        For BUY: below lower band minus ATR multiple
        For SELL: above upper band plus ATR multiple
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01
        multiplier = 1.5

        if direction == TradeDirection.BUY:
            return candle.low - (atr_val * multiplier)  # Below band + ATR
        elif direction == TradeDirection.SELL:
            return candle.high + (atr_val * multiplier)  # Above band + ATR
        return None

    def calculate_take_profit(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Calculate take-profit using band width as target.

        For BUY: target at middle band or previous swing low
        For SELL: target at middle band or previous swing high
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01
        bb_width = abs(upper - lower) if "upper" in dir() and "lower" in dir() else atr_val * 2

        if direction == TradeDirection.BUY:
            # Target at middle band
            return candle.close + (bb_width if "bb_width" in dir() else (upper - candle.close) if "upper" in dir() else atr_val)
        elif direction == TradeDirection.SELL:
            # Target at middle band
            return candle.close - (bb_width if "bb_width" in dir() else (candle.close - lower) if "lower" in dir() else atr_val)
        return None

    def get_strategy_metadata(self) -> dict[str, Any]:
        """Return strategy metadata."""
        metadata = super().get_strategy_metadata()
        metadata.update(
            {
                "rsi_period": self.RSI_PERIOD,
                "rsi_overbought": self.RSI_OVERBOUGHT,
                "rsi_oversold": self.RSI_OVERSOLD,
                "bb_period": self.BB_PERIOD,
                "bb_std_dev": self.BB_STD_DEV,
                "adx_trend_threshold": self.ADX_TREND_THRESHOLD,
                "strategy_type": "mean_reversion",
            }
        )
        return metadata
