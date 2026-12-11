"""MarketStructureAnalyzer - Swing structure and key levels.

Implements swing-high/low identification, support/resistance levels,
confirmed market-structure break detection and market-structure context.

All methods accept an optional ``as_of_index`` so that historical analysis
only uses candles up to and including that index, preventing future-candle
information leakage.
"""

from __future__ import annotations

from app.core.models import Candle


class MarketStructureAnalyzer:
    """Identifies market structure: swings, S/R levels, and breaks."""

    SWING_LOOKBACK = 2

    @staticmethod
    def _slice(candles: list[Candle], as_of_index: int | None) -> list[Candle]:
        if as_of_index is None:
            return candles
        return candles[: as_of_index + 1]

    def _swing_indices(
        self, candles: list[Candle], kind: str, lookback: int, as_of_index: int | None
    ) -> list[int]:
        data = self._slice(candles, as_of_index)
        lb = lookback
        indices: list[int] = []
        for i in range(lb, len(data) - lb):
            window_high = max(c.high for c in data[i - lb : i + lb + 1])
            window_low = min(c.low for c in data[i - lb : i + lb + 1])
            if (kind == "high" and data[i].high == window_high) or (kind == "low" and data[i].low == window_low):
                indices.append(i)
        return indices

    def find_swing_highs(
        self, candles: list[Candle], lookback: int | None = None,
        as_of_index: int | None = None,
    ) -> list[int]:
        """Return indices of confirmed swing highs."""
        lb = lookback or self.SWING_LOOKBACK
        return self._swing_indices(candles, "high", lb, as_of_index)

    def find_swing_lows(
        self, candles: list[Candle], lookback: int | None = None,
        as_of_index: int | None = None,
    ) -> list[int]:
        """Return indices of confirmed swing lows."""
        lb = lookback or self.SWING_LOOKBACK
        return self._swing_indices(candles, "low", lb, as_of_index)

    def resistance_levels(
        self, candles: list[Candle], lookback: int | None = None,
        as_of_index: int | None = None,
    ) -> list[float]:
        """Return resistance levels derived from swing highs."""
        data = self._slice(candles, as_of_index)
        return [data[i].high for i in self.find_swing_highs(data, lookback, None)]

    def support_levels(
        self, candles: list[Candle], lookback: int | None = None,
        as_of_index: int | None = None,
    ) -> list[float]:
        """Return support levels derived from swing lows."""
        data = self._slice(candles, as_of_index)
        return [data[i].low for i in self.find_swing_lows(data, lookback, None)]

    def detect_structure_break(
        self, candles: list[Candle], lookback: int | None = None,
    ) -> str | None:
        """Detect a confirmed market-structure break on the latest bar.

        A bullish break is a close above the most recent prior swing high; a
        bearish break is a close below the most recent prior swing low. Only
        data up to the latest bar is used (no future leakage). Returns
        ``"bullish"``, ``"bearish"`` or ``None``.
        """
        if len(candles) < 3:
            return None
        # Analyze structure using only prior bars (exclude the latest bar).
        prior_index = len(candles) - 2
        resistances = self.resistance_levels(candles, lookback, prior_index)
        supports = self.support_levels(candles, lookback, prior_index)
        last_close = candles[-1].close

        if resistances and last_close > resistances[-1]:
            return "bullish"
        if supports and last_close < supports[-1]:
            return "bearish"
        return None

    def get_market_structure_context(
        self, candles: list[Candle], as_of_index: int | None = None,
    ) -> dict[str, object]:
        """Return a summarized market-structure context."""
        data = self._slice(candles, as_of_index)
        if not data:
            return {
                "swing_highs": [], "swing_lows": [],
                "resistance": [], "support": [],
                "structure_break": None,
            }
        return {
            "swing_highs": self.find_swing_highs(data),
            "swing_lows": self.find_swing_lows(data),
            "resistance": self.resistance_levels(data),
            "support": self.support_levels(data),
            "structure_break": self.detect_structure_break(data),
        }
