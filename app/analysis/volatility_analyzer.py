"""VolatilityAnalyzer - Volatility measurement and classification.

Implements ATR-based volatility, historical volatility comparison, high/low
volatility classification, volatility spike detection, and dynamic
stop-distance calculation.
"""

from __future__ import annotations

from enum import StrEnum

import numpy as np

from app.analysis.indicator_engine import IndicatorEngine
from app.core.models import Candle


class VolatilityLevel(StrEnum):
    """Volatility classification."""

    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class VolatilityAnalyzer:
    """Measures and classifies market volatility using ATR."""

    ATR_PERIOD = 14
    HIGH_MULTIPLIER = 1.5
    LOW_MULTIPLIER = 0.5
    SPIKE_MULTIPLIER = 2.0
    DEFAULT_STOP_MULTIPLIER = 2.0

    def atr_volatility(self, candles: list[Candle], period: int | None = None) -> float:
        """Return the latest ATR value for the given candles."""
        p = period or self.ATR_PERIOD
        if len(candles) < p + 1:
            return 0.0

        highs = np.array([c.high for c in candles], dtype=float)
        lows = np.array([c.low for c in candles], dtype=float)
        closes = np.array([c.close for c in candles], dtype=float)
        atr_series = IndicatorEngine.atr(highs, lows, closes, p)
        if len(atr_series) == 0 or np.isnan(atr_series[-1]):
            return 0.0
        return float(atr_series[-1])

    def historical_atr_baseline(
        self, candles: list[Candle], period: int | None = None
    ) -> float:
        """Return the mean ATR as a historical volatility baseline."""
        p = period or self.ATR_PERIOD
        if len(candles) < p + 1:
            return 0.0

        highs = np.array([c.high for c in candles], dtype=float)
        lows = np.array([c.low for c in candles], dtype=float)
        closes = np.array([c.close for c in candles], dtype=float)
        atr_series = IndicatorEngine.atr(highs, lows, closes, p)
        valid = atr_series[~np.isnan(atr_series)]
        if len(valid) == 0:
            return 0.0
        return float(np.mean(valid))

    def compare_historical_volatility(
        self, current_atr: float, baseline_atr: float
    ) -> float:
        """Return the current-to-historical volatility ratio (guards zero)."""
        if baseline_atr <= 0:
            return 0.0
        return current_atr / baseline_atr

    def classify_volatility(
        self, current_atr: float, baseline_atr: float
    ) -> VolatilityLevel:
        """Classify volatility as HIGH, NORMAL or LOW versus the baseline."""
        ratio = self.compare_historical_volatility(current_atr, baseline_atr)
        if ratio >= self.HIGH_MULTIPLIER:
            return VolatilityLevel.HIGH
        if ratio <= self.LOW_MULTIPLIER and ratio > 0:
            return VolatilityLevel.LOW
        return VolatilityLevel.NORMAL

    def detect_volatility_spike(
        self,
        current_atr: float,
        baseline_atr: float,
        threshold: float | None = None,
    ) -> bool:
        """Return True when current volatility spikes above the threshold."""
        mult = threshold or self.SPIKE_MULTIPLIER
        ratio = self.compare_historical_volatility(current_atr, baseline_atr)
        return ratio >= mult

    def dynamic_stop_distance(
        self, atr_value: float, multiplier: float | None = None
    ) -> float:
        """Return a dynamic stop distance based on ATR."""
        mult = multiplier or self.DEFAULT_STOP_MULTIPLIER
        if atr_value <= 0:
            return 0.0
        return atr_value * mult
