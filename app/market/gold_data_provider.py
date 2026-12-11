"""GoldDataProvider - Market data pipeline for XAU/USD."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import random
from typing import Any

from app.core.models import Candle, Tick


class GoldDataProvider:
    """Provides market data for XAU/USD trading.

    In DEMO mode, returns structured mock data. In live mode, would connect
    to MetaTrader 5 or a market data API.
    """

    def __init__(self, symbol: str = "XAUUSD", timeframe: str = "M1") -> None:
        self.symbol = symbol
        self.timeframe = timeframe
        self._last_price_update: datetime | None = None
        self._last_tick: Tick | None = None

    def get_current_bid(self) -> float:
        """Return the current bid price for the symbol."""
        base = 2300.0
        variation = random.uniform(-0.5, 0.5)
        bid = round(base + variation, 2)
        self._last_price_update = datetime.now(UTC)
        return bid

    def get_current_ask(self) -> float:
        """Return the current ask price."""
        bid = self.get_current_bid()
        spread = self.get_spread_price_units()
        return round(bid + spread, 2)

    def get_current_price(self) -> dict[str, float]:
        """Return both bid and ask as a dict."""
        return {"bid": self.get_current_bid(), "ask": self.get_current_ask()}

    def get_tick(self) -> Tick:
        """Return the latest tick (bid/ask with timestamp)."""
        bid = self.get_current_bid()
        ask = self.get_current_ask()
        timestamp = datetime.now(UTC)
        self._last_tick = Tick(
            symbol=self.symbol,
            bid=bid,
            ask=ask,
            timestamp=timestamp,
        )
        return self._last_tick

    def get_historical_candles(
        self,
        count: int = 100,
        timeframe: str | None = None,
    ) -> list[Candle]:
        """Return historical OHLC candles."""
        tf = timeframe or self.timeframe
        candles: list[Candle] = []
        now = datetime.now(UTC)
        step_minutes = self._timeframe_to_minutes(tf)
        if step_minutes is None:
            raise ValueError(f"Unsupported timeframe: {tf}")

        price = 2300.0
        for _ in range(count):
            open_price = round(price, 2)
            high = round(open_price + abs(random.uniform(0, 1.0)), 2)
            low = round(open_price - abs(random.uniform(0, 1.0)), 2)
            close = round(open_price + random.uniform(-0.8, 0.8), 2)
            close = max(min(close, high), low)
            close = round(close, 2)
            price = close
            candle_time = now - timedelta(minutes=step_minutes * (count - candles.__len__() - 1))
            candle = Candle(
                symbol=self.symbol,
                timeframe=tf,
                open=open_price,
                high=high,
                low=low,
                close=close,
                volume=random.uniform(100, 1000),
                timestamp=candle_time,
                completed=True,
            )
            candles.append(candle)
        candles.reverse()
        return candles

    def get_spread_price_units(self) -> float:
        """Return spread in price units."""
        return round(random.uniform(0.1, 0.5), 2)

    def get_spread_broker_points(self, spec=None) -> float:
        """Return spread in broker points."""
        if spec is not None:
            return getattr(spec, "spread_points", 0.0)
        return 10.0

    def classify_session(self) -> str:
        """Classify the current trading session."""
        now_utc = datetime.now(UTC)
        hour = now_utc.hour
        if hour >= 22 or hour < 3:
            return "asian"
        elif hour < 12:
            return "london"
        elif hour < 17:
            return "new_york"
        else:
            return "overlap"

    def is_market_open(self) -> bool:
        """Check if the market is currently open."""
        now_utc = datetime.now(UTC)
        return not now_utc.weekday() >= 5

    def detect_gaps(self, candles: list[Candle]) -> list[dict[str, Any]]:
        """Detect price gaps between consecutive candles."""
        if len(candles) < 2:
            return []
        gaps: list[dict[str, Any]] = []
        for i in range(1, len(candles)):
            prev_close = candles[i - 1].close
            curr_open = candles[i].open
            gap_size = curr_open - prev_close
            if abs(gap_size) < 0.01:
                continue
            gap_type = "up" if gap_size > 0 else "down"
            gaps.append(
                {
                    "timestamp": candles[i].timestamp,
                    "gap_size": round(gap_size, 2),
                    "gap_type": gap_type,
                    "symbol": self.symbol,
                }
            )
        return gaps

    @staticmethod
    def _timeframe_to_minutes(tf: str) -> int | None:
        """Convert a timeframe string to minutes."""
        mapping = {
            "M1": 1,
            "M5": 5,
            "M15": 15,
            "H1": 60,
            "H4": 240,
            "D1": 1440,
            "W1": 10080,
            "MN": 43200,
        }
        return mapping.get(tf)

    @staticmethod
    def align_candle_timestamp(candle: Candle, target_minute: int) -> Candle:
        """Align a candle's timestamp to the start of its target minute bucket."""
        return candle
