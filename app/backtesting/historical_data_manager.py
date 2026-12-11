"""HistoricalDataManager - Validated historical dataset storage.

Ingests historical candles, validates them, removes duplicate timestamps,
verifies timeframe consistency, stores versioned datasets and records
provenance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.core.models import Candle


@dataclass
class Dataset:
    """A stored, validated historical dataset."""

    symbol: str
    timeframe: str
    candles: list[Candle]
    version: int
    provenance: dict[str, str] = field(default_factory=dict)


class HistoricalDataManager:
    """Stores validated, deduplicated, versioned candle datasets."""

    def __init__(self) -> None:
        self._datasets: dict[str, Dataset] = {}
        self._versions: dict[str, int] = {}

    @staticmethod
    def _is_structurally_valid(candle: Candle) -> bool:
        """Structural validation only (freshness is irrelevant historically)."""
        if min(candle.open, candle.high, candle.low, candle.close) <= 0:
            return False
        if candle.high < max(candle.open, candle.close):
            return False
        return candle.low <= min(candle.open, candle.close)

    @staticmethod
    def _key(symbol: str, timeframe: str) -> str:
        return f"{symbol}:{timeframe}"

    @staticmethod
    def remove_duplicates(candles: list[Candle]) -> list[Candle]:
        """Remove duplicate timestamps, keeping the last occurrence, sorted."""
        by_ts: dict[datetime, Candle] = {}
        for candle in candles:
            by_ts[candle.timestamp] = candle
        return [by_ts[ts] for ts in sorted(by_ts)]

    @staticmethod
    def validate_timeframe_consistency(candles: list[Candle], timeframe: str) -> bool:
        return all(c.timeframe == timeframe for c in candles)

    def ingest(
        self,
        candles: list[Candle],
        symbol: str,
        timeframe: str,
        source: str = "unknown",
    ) -> Dataset:
        """Validate, deduplicate and store a dataset (increments version)."""
        if not self.validate_timeframe_consistency(candles, timeframe):
            raise ValueError("timeframe mismatch across candles")  # noqa: TRY003

        deduped = self.remove_duplicates(candles)
        valid = [c for c in deduped if self._is_structurally_valid(c)]

        key = self._key(symbol, timeframe)
        version = self._versions.get(key, 0) + 1
        self._versions[key] = version

        dataset = Dataset(
            symbol=symbol,
            timeframe=timeframe,
            candles=valid,
            version=version,
            provenance={
                "source": source,
                "candle_count": str(len(valid)),
                "input_count": str(len(candles)),
                "created_at": datetime.now(UTC).isoformat(),
            },
        )
        self._datasets[key] = dataset
        return dataset

    def get(self, symbol: str, timeframe: str) -> Dataset | None:
        return self._datasets.get(self._key(symbol, timeframe))

    def list_datasets(self) -> list[str]:
        return sorted(self._datasets.keys())
