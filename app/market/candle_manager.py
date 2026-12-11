"""CandleManager - Candle storage and validation pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
# typing not used directly

from app.core.models import Candle


class CandleManager:
    """Manages candle storage, validation, and lifecycle."""

    def __init__(self) -> None:
        self._candles: dict[str, list[Candle]] = {}
        self._last_update: dict[str, datetime] = {}

    def add_candle(self, candle: Candle, timeframe: str | None = None) -> bool:
        tf = timeframe or self._infer_timeframe(candle)
        if tf not in self._candles:
            self._candles[tf] = []
            self._last_update[tf] = datetime.now(timezone.utc)
        candles = self._candles[tf]
        for existing in candles:
            if existing.timestamp == candle.timestamp:
                if candle.volume > existing.volume:
                    candles.remove(existing)
                else:
                    return False
        if not self._validate_ohlc(candle):
            return False
        candles.append(candle)
        self._last_update[tf] = candle.timestamp
        return True

    def get_latest_candle(self, timeframe: str | None = None) -> Candle | None:
        tf = timeframe or self._detect_primary_timeframe()
        candles = self._candles.get(tf)
        return candles[-1] if candles else None

    def get_completed_candles(
        self, timeframe: str | None = None, limit: int = 100
    ) -> list[Candle]:
        tf = timeframe or self._detect_primary_timeframe()
        candles = self._candles.get(tf, [])
        completed = [c for c in candles if c.completed]
        return completed[-limit:] if limit else completed

    def get_latest_completed_candle(self, timeframe: str | None = None) -> Candle | None:
        completed = self.get_completed_candles(timeframe=timeframe, limit=1)
        return completed[0] if completed else None

    def detect_new_candles(self, timeframe: str | None = None) -> list[Candle]:
        tf = timeframe or self._detect_primary_timeframe()
        return self._candles.get(tf, [])

    def _validate_ohlc(self, candle: Candle) -> bool:
        if candle.high < max(candle.open, candle.close):
            return False
        if candle.low > min(candle.open, candle.close):
            return False
        return True

    @staticmethod
    def _infer_timeframe(candle: Candle) -> str:
        return candle.timeframe

    @staticmethod
    def _detect_primary_timeframe() -> str:
        return "M1"
