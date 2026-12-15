"""PriceActionAnalyzer - structural price-action read for forecasts and decisions.

Turns raw candles into a compact, deterministic *price-action snapshot* that the
trading engine blends into three places:

* **forecast**  - a directional vote (``bias``) weighted by ``confidence``,
* **order decision** - agreement/conflict gating and confidence adjustment,
* **confidence mechanism** - a ``price_action_score`` component per position.

What it reads
-------------
* **Swing structure** - break of structure (BOS) and change of character
  (CHoCH) around the most recent swing highs/lows (reuses
  :class:`MarketStructureAnalyzer` so swing detection stays consistent).
* **Candlestick patterns** - engulfing, pin bar (hammer / shooting star),
  inside bar, doji and momentum (marubozu) candles on the last closed bar.
* **Imbalance zones** - the nearest fair value gap (FVG) and order block (the
  last opposite candle before an impulse) with their distance in ATR.
* **Location** - where price sits inside the recent range (premium /
  equilibrium / discount) so longs are favoured in discount and shorts in
  premium.
* **Levels** - nearest swing support below and resistance above price.

The output is pure data (``PriceActionSnapshot``) so it is easy to unit test and
serialise into the dashboard planning payload.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.analysis.market_structure_analyzer import MarketStructureAnalyzer
from app.core.models import Candle


def _clamp(value: float) -> float:
    return max(-1.0, min(1.0, float(value)))


@dataclass
class PriceActionSnapshot:
    """Directional price-action read derived from a candle series."""

    bias: float = 0.0
    confidence: float = 0.0
    structure: str = "range"
    structure_direction: int = 0
    structure_strength: float = 0.0
    pattern: str | None = None
    pattern_direction: int = 0
    pattern_strength: float = 0.0
    location: str = "equilibrium"
    location_score: float = 0.0
    fvg: dict[str, Any] | None = None
    order_block: dict[str, Any] | None = None
    nearest_support: float | None = None
    nearest_resistance: float | None = None
    reasons: list[str] = field(default_factory=list)

    def alignment(self, direction: int) -> float:
        """0..1 agreement between the price-action bias and a trade direction.

        ``direction`` is +1 for longs and -1 for shorts. A perfectly aligned
        read scores 1.0, a perfectly opposed one 0.0 and neutral 0.5.
        """
        dot = _clamp(float(direction) * self.bias)
        return round(0.5 + 0.5 * dot, 4)

    def as_dict(self) -> dict[str, Any]:
        """JSON-friendly view for planning / dashboard payloads."""
        return {
            "bias": round(self.bias, 4),
            "confidence": round(self.confidence, 4),
            "structure": self.structure,
            "structure_direction": self.structure_direction,
            "structure_strength": round(self.structure_strength, 4),
            "pattern": self.pattern,
            "pattern_direction": self.pattern_direction,
            "pattern_strength": round(self.pattern_strength, 4),
            "location": self.location,
            "location_score": round(self.location_score, 4),
            "fvg": self.fvg,
            "order_block": self.order_block,
            "nearest_support": self.nearest_support,
            "nearest_resistance": self.nearest_resistance,
            "reasons": list(self.reasons),
        }


class PriceActionAnalyzer:
    """Deterministic price-action snapshot builder."""

    def __init__(self, lookback: int = 60) -> None:
        self.lookback = max(20, int(lookback))
        self._msa = MarketStructureAnalyzer()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def analyze(
        self, candles: list[Candle], atr: float | None = None
    ) -> PriceActionSnapshot:
        """Return the price-action snapshot for ``candles`` (oldest first)."""
        snap = PriceActionSnapshot()
        if not candles or len(candles) < 10:
            return snap
        data = candles[-self.lookback :]
        closed = [c for c in data if getattr(c, "completed", True)] or data
        if len(closed) < 6:
            return snap

        price = float(closed[-1].close)
        range_high = max(c.high for c in data)
        range_low = min(c.low for c in data)
        span = float(range_high - range_low)
        if atr is None or atr <= 0:
            atr = self._atr(closed)
        atr = max(float(atr or 0.0), span * 0.01, 1e-9)

        self._structure(snap, closed, atr)
        self._pattern(snap, closed)
        self._zones(snap, closed, price, atr)
        self._location(snap, price, range_low, range_high, span)
        self._levels(snap, closed, price)

        self._assemble(snap)
        return snap

    # ------------------------------------------------------------------
    # Components
    # ------------------------------------------------------------------
    @staticmethod
    def _atr(candles: list[Candle], period: int = 14) -> float:
        if len(candles) < 2:
            return 0.0
        window = candles[-(period + 1) :]
        true_ranges: list[float] = []
        for prev, cur in zip(window, window[1:]):
            true_ranges.append(
                max(
                    float(cur.high) - float(cur.low),
                    abs(float(cur.high) - float(prev.close)),
                    abs(float(cur.low) - float(prev.close)),
                )
            )
        if not true_ranges:
            return 0.0
        return sum(true_ranges) / len(true_ranges)


    def _structure(
        self, snap: PriceActionSnapshot, candles: list[Candle], atr: float
    ) -> None:
        highs = [candles[i].high for i in self._msa.find_swing_highs(candles)]
        lows = [candles[i].low for i in self._msa.find_swing_lows(candles)]
        last = candles[-1]

        prior = 0
        if len(highs) >= 2 and len(lows) >= 2:
            if highs[-1] > highs[-2] and lows[-1] > lows[-2]:
                prior = 1
            elif highs[-1] < highs[-2] and lows[-1] < lows[-2]:
                prior = -1

        broke_up = bool(highs) and last.close > highs[-1]
        broke_down = bool(lows) and last.close < lows[-1]
        if broke_up:
            snap.structure = "bullish_bos" if prior >= 0 else "bullish_choch"
            snap.structure_direction = 1
            penetration = min(1.0, abs(last.close - highs[-1]) / atr)
            snap.structure_strength = 0.75 + 0.25 * penetration
        elif broke_down:
            snap.structure = "bearish_bos" if prior <= 0 else "bearish_choch"
            snap.structure_direction = -1
            penetration = min(1.0, abs(last.close - lows[-1]) / atr)
            snap.structure_strength = 0.75 + 0.25 * penetration
        else:
            prior_dir = prior
            # Monotonic trends often have no local swings inside the window;
            # fall back to an ATR-normalised slope so structure still registers.
            if prior_dir == 0 and len(candles) >= 9:
                ref = float(candles[-9].close)
                slope = (last.close - ref) / atr
                if slope >= 0.8:
                    prior_dir = 1
                elif slope <= -0.8:
                    prior_dir = -1
                if prior_dir:
                    snap.structure_strength = min(0.6, 0.3 + abs(slope) * 0.05)
            snap.structure_direction = prior_dir
            if not snap.structure_strength:
                snap.structure_strength = 0.45 if prior_dir else 0.0
            snap.structure = (
                "uptrend" if prior_dir > 0 else ("downtrend" if prior_dir < 0 else "range")
            )

    def _pattern(self, snap: PriceActionSnapshot, candles: list[Candle]) -> None:
        if len(candles) < 2:
            return
        prev, cur = candles[-2], candles[-1]
        body = abs(cur.close - cur.open)
        rng = max(float(cur.high) - float(cur.low), 1e-9)
        upper = float(cur.high) - max(cur.open, cur.close)
        lower = min(cur.open, cur.close) - float(cur.low)
        prev_body = abs(prev.close - prev.open)

        # Engulfing: current real body swallows the previous opposite body.
        if (
            cur.close > cur.open
            and prev.close < prev.open
            and cur.close >= prev.open
            and cur.open <= prev.close
        ):
            snap.pattern = "bullish_engulfing"
            snap.pattern_direction = 1
            snap.pattern_strength = 0.7 + 0.2 * min(1.0, body / max(prev_body, 1e-9))
            return
        if (
            cur.close < cur.open
            and prev.close > prev.open
            and cur.open >= prev.close
            and cur.close <= prev.open
        ):
            snap.pattern = "bearish_engulfing"
            snap.pattern_direction = -1
            snap.pattern_strength = 0.7 + 0.2 * min(1.0, body / max(prev_body, 1e-9))
            return

        # Pin bars: long rejection wick, small body, close near the other end.
        if body <= 0.35 * rng and lower >= 2.0 * body and upper <= body:
            snap.pattern = "hammer"
            snap.pattern_direction = 1
            snap.pattern_strength = 0.55 + 0.3 * min(1.0, lower / rng)
            return
        if body <= 0.35 * rng and upper >= 2.0 * body and lower <= body:
            snap.pattern = "shooting_star"
            snap.pattern_direction = -1
            snap.pattern_strength = 0.55 + 0.3 * min(1.0, upper / rng)
            return

        # Inside bar (compression) and doji (indecision) carry no direction.
        if cur.high <= prev.high and cur.low >= prev.low:
            snap.pattern = "inside_bar"
            snap.pattern_direction = 0
            snap.pattern_strength = 0.0
            return
        if body <= 0.1 * rng:
            snap.pattern = "doji"
            snap.pattern_direction = 0
            snap.pattern_strength = 0.0
            return

        # Momentum candle: wide body closing near an extreme (marubozu).
        if body >= 0.65 * rng:
            if cur.close > cur.open and upper <= 0.15 * rng:
                snap.pattern = "bullish_momentum"
                snap.pattern_direction = 1
                snap.pattern_strength = min(1.0, body / rng)
                return
            if cur.close < cur.open and lower <= 0.15 * rng:
                snap.pattern = "bearish_momentum"
                snap.pattern_direction = -1
                snap.pattern_strength = min(1.0, body / rng)


    def _zones(
        self,
        snap: PriceActionSnapshot,
        candles: list[Candle],
        price: float,
        atr: float,
    ) -> None:
        # Nearest fair value gap within the last ~12 candles.
        start = max(1, len(candles) - 12)
        for i in range(len(candles) - 1, start, -1):
            first, third = candles[i - 2], candles[i]
            if third.low > first.high:
                top, bottom, direction = third.low, first.high, 1
            elif third.high < first.low:
                top, bottom, direction = first.low, third.high, -1
            else:
                continue
            mid = (top + bottom) / 2.0
            snap.fvg = {
                "direction": direction,
                "top": round(float(top), 5),
                "bottom": round(float(bottom), 5),
                "mid": round(float(mid), 5),
                "distance_atr": round(abs(price - mid) / atr, 3),
            }
            break

        # Order block: last opposite candle before a >= 1.2 ATR impulse.
        start = max(0, len(candles) - 25)
        for i in range(len(candles) - 3, start, -1):
            candle = candles[i]
            move = max(
                abs(candles[i + 1].close - candle.close),
                abs(candles[i + 2].close - candle.close),
            )
            if move < 1.2 * atr:
                continue
            up_impulse = candles[i + 1].close > candle.close
            if up_impulse and candle.close < candle.open:
                direction = 1
            elif (not up_impulse) and candle.close > candle.open:
                direction = -1
            else:
                continue
            mid = (float(candle.high) + float(candle.low)) / 2.0
            snap.order_block = {
                "direction": direction,
                "top": round(float(candle.high), 5),
                "bottom": round(float(candle.low), 5),
                "mid": round(mid, 5),
                "distance_atr": round(abs(price - mid) / atr, 3),
            }
            break


    def _location(
        self,
        snap: PriceActionSnapshot,
        price: float,
        low: float,
        high: float,
        span: float,
    ) -> None:
        if span <= 0:
            return
        pct = max(0.0, min(1.0, (price - low) / span))
        snap.location_score = _clamp((pct - 0.5) * 2.0)
        if pct >= 0.65:
            snap.location = "premium"
        elif pct <= 0.35:
            snap.location = "discount"
        else:
            snap.location = "equilibrium"

    def _levels(
        self, snap: PriceActionSnapshot, candles: list[Candle], price: float
    ) -> None:
        highs = [candles[i].high for i in self._msa.find_swing_highs(candles)]
        lows = [candles[i].low for i in self._msa.find_swing_lows(candles)]
        above = [float(h) for h in highs if h > price]
        below = [float(l) for l in lows if l < price]
        snap.nearest_resistance = round(min(above), 5) if above else None
        snap.nearest_support = round(max(below), 5) if below else None

    # ------------------------------------------------------------------
    # Composite score
    # ------------------------------------------------------------------
    @staticmethod
    def _assemble(snap: PriceActionSnapshot) -> None:
        contributions: list[tuple[float, float, str]] = []
        if snap.structure_direction:
            contributions.append(
                (
                    0.35,
                    snap.structure_direction * snap.structure_strength,
                    snap.structure,
                )
            )
        if snap.pattern_direction:
            contributions.append(
                (
                    0.25,
                    snap.pattern_direction * snap.pattern_strength,
                    snap.pattern or "pattern",
                )
            )
        fvg = snap.fvg or {}
        if fvg.get("direction"):
            contributions.append((0.15, float(fvg["direction"]) * 0.8, "fvg"))
        ob = snap.order_block or {}
        if ob.get("direction"):
            contributions.append((0.15, float(ob["direction"]) * 0.8, "order_block"))
        if snap.location_score:
            contributions.append((0.10, -snap.location_score, snap.location))

        total_weight = sum(w for w, _, _ in contributions)
        if total_weight <= 0:
            snap.bias = 0.0
            snap.confidence = 0.0
            snap.reasons.append("no decisive price-action signals")
            return

        weighted = sum(w * value for w, value, _ in contributions)
        snap.bias = _clamp(weighted / total_weight)
        agreement = abs(weighted) / total_weight
        coverage = min(1.0, total_weight)
        snap.confidence = round(_clamp(0.35 * coverage + 0.65 * agreement), 4)
        snap.reasons = [
            "%s (%+.2f)" % (label, value) for _, value, label in contributions
        ]




