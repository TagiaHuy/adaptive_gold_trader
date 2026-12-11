"""RegimeDetector - Market regime classification.

Detects trending, ranging, high/low-volatility, breakout and uncertain
regimes, computes normalized trend strength and a regime confidence, and
validates the regime timestamp against the latest candle.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np

from app.analysis.indicator_engine import IndicatorEngine
from app.analysis.trend_analyzer import TrendAnalyzer, TrendDirection
from app.analysis.volatility_analyzer import VolatilityAnalyzer, VolatilityLevel
from app.core.models import Candle, MarketRegime


class RegimeDetectionError(ValueError):
    """Raised when regime detection receives invalid input."""

    def __init__(self) -> None:
        super().__init__("regime detection requires at least one candle")


@dataclass
class RegimeResult:
    """Outcome of a regime detection pass."""

    regime: MarketRegime
    confidence: float
    trend_strength: float
    timestamp: datetime

    def is_valid(self) -> bool:
        """A valid result carries a timezone-aware timestamp in [0, 1] bounds."""
        return (
            self.timestamp is not None
            and self.timestamp.tzinfo is not None
            and 0.0 <= self.confidence <= 1.0
            and 0.0 <= self.trend_strength <= 1.0
        )


class RegimeDetector:
    """Classifies the prevailing market regime from a candle series."""

    ADX_PERIOD = 14
    ADX_TREND_THRESHOLD = 25.0
    ATR_PERIOD = 14
    RANGE_LOOKBACK = 20
    BREAKOUT_ATR_MULTIPLE = 0.5

    def __init__(self) -> None:
        self._trend = TrendAnalyzer()
        self._volatility = VolatilityAnalyzer()

    @staticmethod
    def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
        return max(low, min(high, value))

    def _latest_adx(self, candles: list[Candle]) -> float:
        period = self.ADX_PERIOD
        if len(candles) < (period * 2) + 1:
            return 0.0
        highs = np.array([c.high for c in candles], dtype=float)
        lows = np.array([c.low for c in candles], dtype=float)
        closes = np.array([c.close for c in candles], dtype=float)
        adx_series = IndicatorEngine.adx(highs, lows, closes, period)
        valid = adx_series[~np.isnan(adx_series)]
        if len(valid) == 0:
            return 0.0
        return float(valid[-1])

    def _detect_breakout(self, candles: list[Candle], atr: float) -> bool:
        if len(candles) < self.RANGE_LOOKBACK + 1 or atr <= 0:
            return False
        window = candles[-(self.RANGE_LOOKBACK + 1) : -1]
        range_high = max(c.high for c in window)
        range_low = min(c.low for c in window)
        last_close = candles[-1].close
        return (
            last_close > range_high + atr * self.BREAKOUT_ATR_MULTIPLE
            or last_close < range_low - atr * self.BREAKOUT_ATR_MULTIPLE
        )

    def detect(self, candles: list[Candle]) -> RegimeResult:
        """Detect the prevailing market regime from the candle series."""
        if not candles:
            raise RegimeDetectionError()

        timestamp = candles[-1].timestamp
        min_len = max(self.ADX_PERIOD * 2 + 1, self.ATR_PERIOD + 1, self.RANGE_LOOKBACK + 1)
        if len(candles) < min_len:
            return RegimeResult(MarketRegime.UNCERTAIN, 0.0, 0.0, timestamp)

        adx = self._latest_adx(candles)
        trend_strength = self._clamp(adx / 50.0)
        trend = self._trend.detect_trend(candles)

        current_atr = self._volatility.atr_volatility(candles, self.ATR_PERIOD)
        baseline_atr = self._volatility.historical_atr_baseline(candles, self.ATR_PERIOD)
        vol_level = self._volatility.classify_volatility(current_atr, baseline_atr)
        breakout = self._detect_breakout(candles, current_atr)

        if adx >= self.ADX_TREND_THRESHOLD and trend == TrendDirection.UP:
            return RegimeResult(
                MarketRegime.TRENDING_UP,
                self._trend_confidence(adx),
                trend_strength,
                timestamp,
            )
        if adx >= self.ADX_TREND_THRESHOLD and trend == TrendDirection.DOWN:
            return RegimeResult(
                MarketRegime.TRENDING_DOWN,
                self._trend_confidence(adx),
                trend_strength,
                timestamp,
            )
        if breakout:
            return RegimeResult(
                MarketRegime.BREAKOUT, 0.7, trend_strength, timestamp
            )
        if vol_level == VolatilityLevel.HIGH:
            return RegimeResult(
                MarketRegime.HIGH_VOLATILITY, 0.6, trend_strength, timestamp
            )
        if vol_level == VolatilityLevel.LOW:
            return RegimeResult(
                MarketRegime.LOW_VOLATILITY, 0.6, trend_strength, timestamp
            )
        if adx < self.ADX_TREND_THRESHOLD:
            return RegimeResult(
                MarketRegime.RANGING,
                self._range_confidence(adx),
                trend_strength,
                timestamp,
            )
        return RegimeResult(MarketRegime.UNCERTAIN, 0.2, trend_strength, timestamp)

    def _trend_confidence(self, adx: float) -> float:
        return self._clamp(0.5 + (adx - self.ADX_TREND_THRESHOLD) / (self.ADX_TREND_THRESHOLD * 2))

    def _range_confidence(self, adx: float) -> float:
        return self._clamp(1.0 - (adx / self.ADX_TREND_THRESHOLD))

    def calculate_regime_confidence(self, adx: float) -> float:
        """Return a regime confidence derived purely from normalized ADX."""
        return self._trend_confidence(adx)

    def validate_regime_timestamp(
        self, result: RegimeResult, candles: list[Candle]
    ) -> bool:
        """Ensure the result timestamp matches the latest candle (tz-aware)."""
        if not candles:
            return False
        last = candles[-1].timestamp
        return (
            last.tzinfo is not None
            and result.timestamp == last
        )
