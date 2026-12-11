"""DataValidator - Market data validation pipeline.

Validates tick freshness, candle freshness, bid/ask consistency, OHLC structure,
timestamp ordering, missing values, duplicates, abnormal market gaps, and
rejects incomplete or stale data.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.models import Candle, Tick


class DataValidator:
    """Validates market data quality and integrity.

    Performs comprehensive validation checks on ticks and candles to ensure
    data quality before it's used for trading decisions.
    """

    # ---- Tick validation ------------------------------------------------

    @staticmethod
    def validate_tick(tick: Tick) -> list[str]:
        """Validate a tick and return a list of rejection reasons.

        Returns an empty list if the tick is valid, or a list of reasons
        why it was rejected.
        """
        reasons: list[str] = []

        # Check timestamp freshness (tick should be recent)
        now = datetime.now(timezone.utc)
        age = now - tick.timestamp
        if age > timedelta(minutes=5):
            reasons.append("tick_stale")

        # Check bid/ask consistency
        if tick.ask <= tick.bid:
            reasons.append("bid_ge_ask")

        # Check price validity
        if tick.bid <= 0 or tick.ask <= 0:
            reasons.append("non_positive_price")

        return reasons

    # ---- Candle validation ----------------------------------------------

    @staticmethod
    def validate_candle(candle: Candle) -> list[str]:
        """Validate a candle and return a list of rejection reasons."""
        reasons: list[str] = []

        # Check timestamp freshness (candle should not be from the far future or past)
        now = datetime.now(timezone.utc)
        age = abs((now - candle.timestamp).total_seconds())
        if age > 86400:  # 1 day
            reasons.append("candle_stale")

        # Validate OHLC structure
        if candle.high < max(candle.open, candle.close):
            reasons.append("invalid_ohlc_high")
        if candle.low > min(candle.open, candle.close):
            reasons.append("invalid_ohlc_low")

        # Check for invalid price values
        if candle.open <= 0 or candle.high <= 0 or candle.low <= 0 or candle.close <= 0:
            reasons.append("non_positive_price")

        # Check for unrealistic price ranges
        if candle.high - candle.low == 0:
            reasons.append("zero_range")

        return reasons

    # ---- Bid/Ask consistency --------------------------------------------

    @staticmethod
    def validate_bid_ask_consistency(bid: float, ask: float) -> list[str]:
        """Validate bid/ask consistency."""
        reasons: list[str] = []
        if ask <= bid:
            reasons.append("ask_not_greater_than_bid")
        if bid <= 0 or ask <= 0:
            reasons.append("non_positive_price")
        return reasons

    # ---- OHLC structure validation --------------------------------------

    @staticmethod
    def validate_ohlc_structure(open_: float, high: float, low: float, close: float) -> list[str]:
        """Validate OHLC price relationships."""
        reasons: list[str] = []
        if high < max(open_, close):
            reasons.append("high_less_than_max_oc")
        if low > min(open_, close):
            reasons.append("low_greater_than_min_oc")
        if open_ <= 0 or high <= 0 or low <= 0 or close <= 0:
            reasons.append("non_positive_price")
        if high - low == 0:
            reasons.append("zero_range")
        return reasons

    # ---- Timestamp ordering ---------------------------------------------

    @staticmethod
    def validate_timestamp_ordering(timestamps: list[datetime]) -> list[str]:
        """Validate that timestamps are in ascending order."""
        reasons: list[str] = []
        if len(timestamps) < 2:
            return reasons
        for i in range(1, len(timestamps)):
            if timestamps[i] <= timestamps[i - 1]:
                reasons.append("timestamp_not_ascending")
                break
        return reasons

    # ---- Missing values detection ---------------------------------------

    @staticmethod
    def detect_missing_values(tick: Tick | None, candle: Candle | None) -> list[str]:
        """Detect missing values in tick or candle data."""
        reasons: list[str] = []
        if tick is None:
            reasons.append("missing_tick")
        if candle is None:
            reasons.append("missing_candle")
        # Check for zero or negative values that should be positive
        if tick is not None:
            if tick.bid <= 0 or tick.ask <= 0:
                reasons.append("non_positive_tick_price")
        if candle is not None:
            if candle.open <= 0 or candle.high <= 0 or candle.low <= 0 or candle.close <= 0:
                reasons.append("non_positive_candle_price")
        return reasons

    # ---- Duplicate detection --------------------------------------------

    @staticmethod
    def detect_duplicates(ticks: list[Tick], candles: list[Candle]) -> list[str]:
        """Detect duplicate records in tick or candle data."""
        reasons: list[str] = []
        # Check for duplicate ticks by timestamp
        timestamps = [t.timestamp for t in ticks]
        if len(timestamps) != len(set(timestamps)):
            reasons.append("duplicate_ticks")
        # Check for duplicate candles by timestamp
        candle_timestamps = [c.timestamp for c in candles]
        if len(candle_timestamps) != len(set(candle_timestamps)):
            reasons.append("duplicate_candles")
        return reasons

    # ---- Abnormal market gap detection ----------------------------------

    @staticmethod
    def detect_abnormal_gaps(candles: list[Candle]) -> list[dict[str, Any]]:
        """Detect abnormal market gaps between consecutive candles."""
        gaps: list[dict[str, Any]] = []
        if len(candles) < 2:
            return gaps
        for i in range(1, len(candles)):
            prev_close = candles[i - 1].close
            curr_open = candles[i].open
            gap_size = curr_open - prev_close
            # Abnormal gap: greater than 1% of price
            if abs(gap_size) > max(curr_open, prev_close) * 0.01:
                gap_type = "up" if gap_size > 0 else "down"
                gaps.append(
                    {
                        "timestamp": candles[i].timestamp,
                        "gap_size": round(gap_size, 2),
                        "gap_type": gap_type,
                        "severity": "abnormal",
                    }
                )
        return gaps

    # ---- Incomplete data rejection --------------------------------------

    @staticmethod
    def reject_incomplete_data(candle: Candle) -> bool:
        """Check if a candle should be rejected as incomplete."""
        # A candle is incomplete if it has missing values or invalid relationships
        if candle.open <= 0 or candle.high <= 0 or candle.low <= 0 or candle.close <= 0:
            return True
        if candle.high < max(candle.open, candle.close):
            return True
        if candle.low > min(candle.open, candle.close):
            return True
        return False

    # ---- Stale data rejection -------------------------------------------

    @staticmethod
    def reject_stale_data(candle: Candle, max_age_seconds: int = 86400) -> bool:
        """Check if a candle should be rejected as stale."""
        now = datetime.now(timezone.utc)
        age = abs((now - candle.timestamp).total_seconds())
        return age > max_age_seconds
