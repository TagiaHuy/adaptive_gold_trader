"""Adaptive risk framework - volatility regimes and adaptive stop placement.

Provides ATR-percentile volatility classification (Low / Normal / High) and an
adaptive stop/target planner that combines swing highs/lows, support/resistance
and a configurable reward:risk ratio. Position *sizing* never uses the target
distance: volume is derived solely from the stop distance (see PositionSizer).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from app.analysis.market_structure_analyzer import MarketStructureAnalyzer
from app.core.models import Candle, TradeDirection


class VolatilityRegime(StrEnum):
    """Market volatility regime derived from the ATR percentile."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


@dataclass
class VolatilitySnapshot:
    """Classification of the current volatility level."""

    regime: VolatilityRegime
    percentile: float          # 0..1 rank of current ATR vs recent true-range
    stop_multiplier: float     # scales the stop distance (<=1 for LOW, >1 HIGH)


@dataclass
class AdaptiveStopResult:
    """Adaptively placed stop-loss / take-profit with rationale."""

    direction: TradeDirection
    stop_loss: float
    take_profit: float
    risk: float                 # |entry - SL|
    reward: float               # |TP - entry|
    reward_risk: float
    regime: VolatilityRegime
    volatility_percentile: float
    sl_basis: str               # where the stop was anchored
    tp_basis: str               # where the target was anchored


def true_ranges(
    highs: list[float], lows: list[float], closes: list[float]
) -> np.ndarray:
    """Wilder-style true range array from price series."""
    h = np.asarray(highs, dtype=float)
    l = np.asarray(lows, dtype=float)
    c = np.asarray(closes, dtype=float)
    prev_close = np.roll(c, 1)
    prev_close[0] = c[0]
    return np.maximum(h - l, np.maximum(np.abs(h - prev_close), np.abs(l - prev_close)))


def atr_and_percentile(
    highs: list[float], lows: list[float], closes: list[float], period: int = 14
) -> tuple[float, float] | None:
    """Return (current ATR, percentile of ATR within the true-range distribution)."""
    tr = true_ranges(highs, lows, closes)
    if len(tr) < period + 1:
        return None
    atr = float(np.mean(tr[-period:]))
    percentile = float(np.mean(tr <= atr))
    return atr, percentile


def classify_volatility(
    percentile: float,
    low_threshold: float = 0.25,
    high_threshold: float = 0.75,
    low_multiplier: float = 0.75,
    high_multiplier: float = 1.35,
) -> VolatilitySnapshot:
    """Map an ATR percentile to a volatility regime and a stop multiplier.

    In quiet markets (LOW) stops can sit tighter without being whipsawed; in
    turbulent markets (HIGH) stops are widened so noise does not stop the trade
    out. Position sizing (fixed fractional) then reduces volume proportionally,
    so a wider stop never increases the monetary risk.
    """
    if percentile < low_threshold:
        regime, mult = VolatilityRegime.LOW, low_multiplier
    elif percentile > high_threshold:
        regime, mult = VolatilityRegime.HIGH, high_multiplier
    else:
        regime, mult = VolatilityRegime.NORMAL, 1.0
    return VolatilitySnapshot(regime, round(percentile, 4), round(mult, 4))


class AdaptiveStopPlanner:
    """Places SL/TP from market structure, volatility and a reward:risk ratio.

    Stop basis: nearest swing low / support (BUY) or swing high / resistance
    (SELL) below/above entry, with a regime-scaled ATR buffer and clamped to
    sane ATR bounds. Target basis: the nearest structural level that clears the
    configured reward:risk ratio, else a measured move, never below the ratio.
    """

    def __init__(
        self,
        low_multiplier: float = 0.75,
        high_multiplier: float = 1.35,
        buffer_multiplier: float = 0.5,
        min_stop_atr: float = 0.5,
        max_stop_atr: float = 3.0,
        max_target_atr: float = 8.0,
        default_reward_risk: float = 1.5,
    ) -> None:
        self.low_multiplier = low_multiplier
        self.high_multiplier = high_multiplier
        self.buffer_multiplier = buffer_multiplier
        self.min_stop_atr = min_stop_atr
        self.max_stop_atr = max_stop_atr
        self.max_target_atr = max_target_atr
        self.default_reward_risk = default_reward_risk
        self._analyzer = MarketStructureAnalyzer()

    def plan(
        self,
        direction: TradeDirection,
        entry: float,
        candles: list[Candle],
        atr: float,
        reward_risk: float | None = None,
        digits: int = 2,
    ) -> AdaptiveStopResult | None:
        """Plan adaptive SL/TP. Returns None if inputs are unusable."""
        rr = self.default_reward_risk if reward_risk is None else reward_risk
        lookback = min(len(candles), 50)
        if atr <= 0 or lookback < 5:
            return None

        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        closes = [c.close for c in candles]
        pct_result = atr_and_percentile(highs, lows, closes)
        percentile = pct_result[1] if pct_result else 0.5
        snapshot = classify_volatility(
            percentile,
            low_multiplier=self.low_multiplier,
            high_multiplier=self.high_multiplier,
        )

        recent = candles[-lookback:]
        swing_high = max(c.high for c in recent)
        swing_low = min(c.low for c in recent)
        supports = self._analyzer.support_levels(recent)
        resistances = self._analyzer.resistance_levels(recent)
        buffer = atr * self.buffer_multiplier * snapshot.stop_multiplier

        if direction == TradeDirection.BUY:
            bases = [swing_low] + [s for s in supports if s < entry]
            within = [b for b in bases if 0 < entry - b <= atr * self.max_stop_atr]
            sl_base = max(within) if within else swing_low
            sl = sl_base - buffer
            sl = max(sl, entry - atr * self.max_stop_atr)
            sl = min(sl, entry - atr * self.min_stop_atr)
            sl_basis = "support" if any(abs(b - sl_base) < 1e-9 for b in supports) else "swing_low"

            risk = entry - sl
            tp_bases = [r for r in resistances if r - entry >= risk * rr]
            structural = min(tp_bases) if tp_bases else None
            tp = entry + risk * rr
            tp_basis = "measured"
            if structural is not None:
                tp = max(tp, structural)
                tp_basis = "resistance"
            tp = min(tp, entry + atr * self.max_target_atr)
        else:
            bases = [swing_high] + [r for r in resistances if r > entry]
            within = [b for b in bases if 0 < b - entry <= atr * self.max_stop_atr]
            sl_base = min(within) if within else swing_high
            sl = sl_base + buffer
            sl = min(sl, entry + atr * self.max_stop_atr)
            sl = max(sl, entry + atr * self.min_stop_atr)
            sl_basis = "resistance" if any(abs(b - sl_base) < 1e-9 for b in resistances) else "swing_high"

            risk = sl - entry
            tp_bases = [s for s in supports if entry - s >= risk * rr]
            structural = max(tp_bases) if tp_bases else None
            tp = entry - risk * rr
            tp_basis = "measured"
            if structural is not None:
                tp = min(tp, structural)
                tp_basis = "support"
            tp = max(tp, entry - atr * self.max_target_atr)

        return AdaptiveStopResult(
            direction=direction,
            stop_loss=round(sl, digits),
            take_profit=round(tp, digits),
            risk=round(risk, digits),
            reward=round(abs(tp - entry), digits),
            reward_risk=round(abs(tp - entry) / risk, 3) if risk > 0 else 0.0,
            regime=snapshot.regime,
            volatility_percentile=snapshot.percentile,
            sl_basis=sl_basis,
            tp_basis=tp_basis,
        )