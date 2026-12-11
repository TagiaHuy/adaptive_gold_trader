"""TrendAnalyzer - Directional trend analysis across timeframes.

Implements directional trend identification, EMA crossover detection,
higher-high/lower-low detection, higher-timeframe trend analysis and
multi-timeframe alignment. Returns a directional bias or no bias.
"""

from __future__ import annotations

from enum import StrEnum

import numpy as np

from app.analysis.indicator_engine import IndicatorEngine
from app.core.models import Candle, TradeDirection


class TrendDirection(StrEnum):
    """Directional trend state."""

    UP = "up"
    DOWN = "down"
    NONE = "none"


class TrendAnalyzer:
    """Analyzes trend direction using EMAs and swing structure."""

    FAST_EMA_PERIOD = 10
    SLOW_EMA_PERIOD = 21
    SWING_LOOKBACK = 2

    @staticmethod
    def _highs(candles: list[Candle]) -> np.ndarray:
        return np.array([c.high for c in candles], dtype=float)

    @staticmethod
    def _lows(candles: list[Candle]) -> np.ndarray:
        return np.array([c.low for c in candles], dtype=float)

    @staticmethod
    def _closes(candles: list[Candle]) -> np.ndarray:
        return np.array([c.close for c in candles], dtype=float)

    def detect_trend(
        self,
        candles: list[Candle],
        fast_period: int | None = None,
        slow_period: int | None = None,
    ) -> TrendDirection:
        """Identify the current directional trend.

        Uses EMA fast/slow alignment combined with swing structure. Returns
        ``NONE`` if there is no clear directional bias or data is insufficient.
        """
        fast = fast_period or self.FAST_EMA_PERIOD
        slow = slow_period or self.SLOW_EMA_PERIOD

        if len(candles) < slow:
            return TrendDirection.NONE

        closes = self._closes(candles)
        fast_ema = IndicatorEngine.ema_array(closes, fast)[-1]
        slow_ema = IndicatorEngine.ema_array(closes, slow)[-1]
        if np.isnan(fast_ema) or np.isnan(slow_ema):
            return TrendDirection.NONE

        higher_highs = self.detect_higher_highs(candles)
        lower_lows = self.detect_lower_lows(candles)

        if fast_ema > slow_ema and higher_highs:
            return TrendDirection.UP
        if fast_ema < slow_ema and lower_lows:
            return TrendDirection.DOWN
        if fast_ema > slow_ema:
            return TrendDirection.UP
        if fast_ema < slow_ema:
            return TrendDirection.DOWN
        return TrendDirection.NONE

    def detect_ema_crossover(
        self,
        candles: list[Candle],
        fast_period: int | None = None,
        slow_period: int | None = None,
    ) -> str | None:
        """Detect a fresh EMA crossover on the most recent bar.

        Returns ``"bullish"``, ``"bearish"`` or ``None`` when no crossover.
        """
        fast = fast_period or self.FAST_EMA_PERIOD
        slow = slow_period or self.SLOW_EMA_PERIOD
        if len(candles) < slow + 1:
            return None

        closes = self._closes(candles)
        fast_ema = IndicatorEngine.ema_array(closes, fast)
        slow_ema = IndicatorEngine.ema_array(closes, slow)
        if len(fast_ema) < 2 or len(slow_ema) < 2:
            return None

        prev_fast, curr_fast = fast_ema[-2], fast_ema[-1]
        prev_slow, curr_slow = slow_ema[-2], slow_ema[-1]
        if any(np.isnan(x) for x in (prev_fast, curr_fast, prev_slow, curr_slow)):
            return None

        if prev_fast <= prev_slow and curr_fast > curr_slow:
            return "bullish"
        if prev_fast >= prev_slow and curr_fast < curr_slow:
            return "bearish"
        return None

    @staticmethod
    def _swing_points(values: np.ndarray, lookback: int) -> list[float]:
        """Return confirmed swing highs (past-only, no lookahead leakage)."""
        points: list[float] = []
        for i in range(lookback, len(values) - lookback):
            window = values[i - lookback : i + lookback + 1]
            if values[i] == window.max():
                points.append(float(values[i]))
        return points

    def detect_higher_highs(
        self, candles: list[Candle], lookback: int | None = None
    ) -> bool:
        """Return True when the latest two swing highs are rising."""
        lb = lookback or self.SWING_LOOKBACK
        if len(candles) < (lb * 2) + 1:
            return False
        highs = self._swing_points(self._highs(candles), lb)
        if len(highs) < 2:
            return False
        return highs[-1] > highs[-2]

    def detect_lower_lows(
        self, candles: list[Candle], lookback: int | None = None
    ) -> bool:
        """Return True when the latest two swing lows are falling."""
        lb = lookback or self.SWING_LOOKBACK
        if len(candles) < (lb * 2) + 1:
            return False
        # Swing lows are local minima of lows; analyze maxima of negated lows.
        neg_lows = self._swing_points(-self._lows(candles), lb)
        if len(neg_lows) < 2:
            return False
        # Lower low means the actual low value decreased.
        return (-neg_lows[-1]) < (-neg_lows[-2])

    def analyze_higher_timeframe(
        self, higher_candles: list[Candle]
    ) -> TrendDirection:
        """Return the trend direction of a higher timeframe."""
        return self.detect_trend(higher_candles)

    def multi_timeframe_alignment(
        self, trends: dict[str, TrendDirection]
    ) -> bool:
        """Return True when all provided timeframes agree on a direction."""
        non_none = [t for t in trends.values() if t != TrendDirection.NONE]
        if len(non_none) < 2:
            return False
        return all(t == non_none[0] for t in non_none)

    def get_directional_bias(
        self, candles: list[Candle]
    ) -> TradeDirection | None:
        """Return a trade direction bias, or None when there is no bias."""
        trend = self.detect_trend(candles)
        if trend == TrendDirection.UP:
            return TradeDirection.BUY
        if trend == TrendDirection.DOWN:
            return TradeDirection.SELL
        return None
