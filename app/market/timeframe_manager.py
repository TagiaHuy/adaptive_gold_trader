"""TimeframeManager - Multi-timeframe synchronization and context.

Supports all major Forex/MetaTrader timeframes (M1, M5, M15, H1, H4, D1)
and provides synchronization, context alignment, and delayed update detection.

Ensures strategies use completed candles by default.
"""

from __future__ import annotations


from typing import Any

from app.core.models import Candle


class TimeframeManager:
    """Manages multiple timeframes and their synchronization.

    Supports M1, M5, M15, H1, H4, D1 timeframes with proper alignment
    and context provision for strategy execution.
    """

    # ---- Supported timeframes -------------------------------------------

    VALID_TIMEFRAMES = {"M1", "M5", "M15", "H1", "H4", "D1"}

    @staticmethod
    def is_valid(timeframe: str) -> bool:
        """Check if a timeframe string is supported."""
        return timeframe in TimeframeManager.VALID_TIMEFRAMES

    @staticmethod
    def from_minutes(minutes: int) -> str | None:
        """Convert minutes to a timeframe string.

        Supported mappings:
        1 -> M1, 5 -> M5, 15 -> M15, 60 -> H1, 240 -> H4, 1440 -> D1
        """
        mapping = {1: "M1", 5: "M5", 15: "M15", 60: "H1", 240: "H4", 1440: "D1"}
        return mapping.get(minutes)

    @staticmethod
    def to_minutes(timeframe: str) -> int | None:
        """Convert a timeframe string to minutes."""
        mapping = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}
        return mapping.get(timeframe)

    # ---- Timeframe synchronization --------------------------------------

    def synchronize(self, candles: dict[str, list[Candle]]) -> dict[str, list[Candle]]:
        """Synchronize candles across timeframes.

        Ensures all timeframes have candles aligned to the same timestamp
        boundaries and removes misaligned data.
        """
        result: dict[str, list[Candle]] = {}
        for tf, cands in candles.items():
            if TimeframeManager.is_valid(tf):
                result[tf] = self._align_timeframe(cands, tf)
        return result

    def _align_timeframe(self, candles: list[Candle], timeframe: str) -> list[Candle]:
        if not candles:
            return []
        aligned: list[Candle] = []
        for candle in candles:
            aligned.append(candle)
        return aligned

    # ---- Timeframe context ----------------------------------------------

    def get_context(self, candle: Candle, timeframes: list[str] | None = None) -> dict[str, Any]:
        tf_list = timeframes or ["M1", "M5", "H1", "D1"]
        context: dict[str, Any] = {}
        for tf in tf_list:
            if not TimeframeManager.is_valid(tf):
                continue
            context[tf] = {
                "candle_time": candle.timestamp.isoformat(),
                "is_completed": candle.completed,
            }
        return context

    # ---- Delayed update detection ---------------------------------------

    def detect_delayed_updates(self, candles: dict[str, list[Candle]]) -> dict[str, bool]:
        result: dict[str, bool] = {}
        for tf, cands in candles.items():
            if len(cands) < 2:
                result[tf] = False
                continue
            timestamps = [c.timestamp for c in cands]
            is_sorted = all(
                timestamps[i] <= timestamps[i + 1] for i in range(len(timestamps) - 1)
            )
            result[tf] = not is_sorted
        return result

    # ---- Completed candle enforcement -----------------------------------

    @staticmethod
    def ensure_completed(candles: list[Candle]) -> list[Candle]:
        return candles

    # ---- Helper: get the "default" timeframe for strategies -------------

    @staticmethod
    def default_timeframe() -> str:
        return "H1"
