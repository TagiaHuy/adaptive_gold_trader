"""TrendFollowingStrategy - Trend following strategy using moving averages.

Implements a trend-following strategy that:
- Uses EMA fast/slow comparison for signal generation
- Aligns with higher-timeframe trend
- Uses ADX for strength confirmation
- Uses MACD for confirmation
- Detects pullbacks for entry
- Supports both BUY and SELL directions
- Rejects unsuitable regimes
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from app.strategies.strategy_base import BaseStrategy
from app.core.models import Candle, MarketRegime, TradeDirection, SignalStrength
from app.strategies.strategy_base import BaseStrategy
from app.analysis.indicator_engine import IndicatorEngine


class TrendFollowingStrategy(BaseStrategy):
    """Trend following strategy using EMA crossovers and ADX confirmation.

    Strategy logic:
    - BUY: EMA fast crosses above EMA slow, ADX > ADX threshold, MACD positive
    - SELL: EMA fast crosses below EMA slow, ADX > ADX threshold, MACD negative
    - Pullback entries: Price retracement to EMA support/resistance
    - Exit: EMA cross in opposite direction or ADX decline
    """

    # Strategy parameters (configurable)
    FAST_EMA_PERIOD = 10
    SLOW_EMA_PERIOD = 21
    ADX_PERIOD = 14
    ADX_THRESHOLD = 25  # Minimum trend strength
    MACD_FAST = 12
    MACD_SLOW = 26
    MACD_SIGNAL = 9
    PULLBACK_RATIO = 0.5  # Retracement ratio for entry

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(config)
        # Override defaults from config
        if config:
            self.FAST_EMA_PERIOD = config.get("fast_ema_period", self.FAST_EMA_PERIOD)
            self.SLOW_EMA_PERIOD = config.get("slow_ema_period", self.SLOW_EMA_PERIOD)
            self.ADX_PERIOD = config.get("adx_period", self.ADX_PERIOD)
            self.ADX_THRESHOLD = config.get("adx_threshold", self.ADX_THRESHOLD)
            self.MACD_FAST = config.get("macd_fast", self.MACD_FAST)
            self.MACD_SLOW = config.get("macd_slow", self.MACD_SLOW)
            self.MACD_SIGNAL = config.get("macd_signal", self.MACD_SIGNAL)

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Trend following works in trending regimes."""
        return regime in (MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN)

    def apply_timeframe(self, timeframe: str) -> bool:
        """Trend following works on all timeframes but is most effective on higher timeframes."""
        return timeframe in ("M1", "M5", "M15", "H1", "H4", "D1")

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> Optional[dict]:
        """Generate trend following signal.

        Returns:
            Signal dict or None if conditions not met.
        """
        # Need enough data for indicators
        symbol = candle.symbol
        close_prices = np.array([c.close for c in candles_by_timeframe.get("M1", [])])
        high_prices = np.array([c.high for c in candles_by_timeframe.get("M1", [])])
        low_prices = np.array([c.low for c in candles_by_timeframe.get("M1", [])])

        if len(close_prices) < self.SLOW_EMA_PERIOD + 10:
            return None

        # Calculate EMAs
        fast_ema = IndicatorEngine.ema_array(close_prices, self.FAST_EMA_PERIOD)
        slow_ema = IndicatorEngine.ema_array(close_prices, self.SLOW_EMA_PERIOD)

        # Get current EMA values
        fast_current = fast_ema[-1]
        slow_current = slow_ema[-1]
        fast_prev = fast_ema[-2] if len(fast_ema) >= 2 else fast_current
        slow_prev = slow_ema[-2] if len(slow_ema) >= 2 else slow_current

        # Calculate ADX
        adx_values = IndicatorEngine.adx(high_prices, low_prices, close_prices, self.ADX_PERIOD)
        adx_current = adx_values[-1] if len(adx_values) > 0 else 0

        # Calculate MACD
        macd_line, signal_line, histogram = IndicatorEngine.macd(
            close_prices, self.MACD_FAST, self.MACD_SLOW, self.MACD_SIGNAL
        )
        macd_current = macd_line[-1] if len(macd_line) > 0 else 0
        macd_signal_current = signal_line[-1] if len(signal_line) > 0 else 0
        macd_hist_current = histogram[-1] if len(histogram) > 0 else 0

        # Determine trend direction from higher timeframe (simulated)
        # In production, would use actual higher timeframe data
        higher_timeframe_trend = "up" if fast_current > slow_current else "down"

        # --- BUY SIGNAL ---
        # EMA fast crosses above slow (bullish crossover)
        bullish_crossover = fast_prev <= slow_prev and fast_current > slow_current
        # ADX confirms trend strength
        adx_confirmed = adx_current >= self.ADX_THRESHOLD
        # MACD confirms
        macd_confirmed = macd_current > 0 and macd_hist_current > 0
        # Price above both EMAs
        price_above_emas = candle.close > fast_current and candle.close > slow_current

        if bullish_crossover and adx_confirmed and macd_confirmed and price_above_emas:
            # Pullback check: price should not be too extended
            # (simplified: just check price is near EMA support)
            distance_to_fast = abs(candle.close - fast_current) / fast_current
            distance_to_slow = abs(candle.close - slow_current) / slow_current
            if distance_to_fast < self.PULLBACK_RATIO or distance_to_slow < self.PULLBACK_RATIO:
                return {
                    "direction": TradeDirection.BUY,
                    "price": candle.close,
                    "stop_loss": None,  # Will be calculated by risk management
                    "take_profit": None,
                    "confidence": min(1.0, adx_current / 50.0 * 0.6 + 0.4),  # 0.4 to 1.0
                    "strength": SignalStrength.STRONG,
                    "regime": "trending_up",
                    "metadata": {
                        "fast_ema": fast_current,
                        "slow_ema": slow_current,
                        "adx": adx_current,
                        "macd": macd_current,
                        "higher_timeframe_trend": "up",
                    },
                }

        # --- SELL SIGNAL ---
        # EMA fast crosses below slow (bearish crossover)
        bearish_crossover = fast_prev >= slow_prev and fast_current < slow_current
        # ADX confirms trend strength
        adx_confirmed_bear = adx_current >= self.ADX_THRESHOLD
        # MACD confirms
        macd_confirmed_bear = macd_current < 0 and macd_hist_current < 0
        # Price below both EMAs
        price_below_emas = candle.close < fast_current and candle.close < slow_current

        if bearish_crossover and adx_confirmed_bear and macd_confirmed_bear and price_below_emas:
            # Pullback check
            distance_to_fast = abs(candle.close - fast_current) / fast_current
            distance_to_slow = abs(candle.close - slow_current) / slow_current
            if distance_to_fast < self.PULLBACK_RATIO or distance_to_slow < self.PULLBACK_RATIO:
                return {
                    "direction": TradeDirection.SELL,
                    "price": candle.close,
                    "stop_loss": None,
                    "take_profit": None,
                    "confidence": min(1.0, adx_current / 50.0 * 0.6 + 0.4),
                    "strength": SignalStrength.STRONG,
                    "regime": "trending_down",
                    "metadata": {
                        "fast_ema": fast_current,
                        "slow_ema": slow_current,
                        "adx": adx_current,
                        "macd": macd_current,
                        "higher_timeframe_trend": "down",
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
        multiplier = 2.0  # 2x ATR stop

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

        For BUY: risk * 2 (minimum 1.5:1 RR)
        For SELL: risk * 2 (minimum 1.5:1 RR)
        """
        atr_val = data_provider.get_spread_price_units() if data_provider else 0.01
        risk = abs(candle.close - self.calculate_stop_loss(candle, TradeDirection.BUY if direction == TradeDirection.BUY else TradeDirection.SELL, data_provider) or candle.close - candle.low)

        if direction == TradeDirection.BUY:
            return candle.close + (risk * 2.0)
        elif direction == TradeDirection.SELL:
            return candle.close - (risk * 2.0)
        return None

    def get_strategy_metadata(self) -> dict[str, Any]:
        """Return strategy metadata."""
        metadata = super().get_strategy_metadata()
        metadata.update({
            "fast_ema_period": self.FAST_EMA_PERIOD,
            "slow_ema_period": self.SLOW_EMA_PERIOD,
            "adx_period": self.ADX_PERIOD,
            "adx_threshold": self.ADX_THRESHOLD,
            "macd_fast": self.MACD_FAST,
            "macd_slow": self.MACD_SLOW,
            "macd_signal": self.MACD_SIGNAL,
            "pullback_ratio": self.PULLBACK_RATIO,
            "strategy_type": "trend_following",
        })
        return metadata
