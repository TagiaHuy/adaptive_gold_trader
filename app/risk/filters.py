"""TradingFilters - Pre-trade condition filters.

Implements SpreadFilter, SessionFilter, VolatilityFilter, NewsFilter and a
composite TradingFilter. Each filter returns a FilterResult carrying an
approval flag and explicit rejection reasons.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class FilterResult:
    """Result of a filter evaluation."""

    approved: bool
    reasons: list[str] = field(default_factory=list)

    @classmethod
    def ok(cls) -> FilterResult:
        return cls(True, [])

    @classmethod
    def reject(cls, reason: str) -> FilterResult:
        return cls(False, [reason])

    def merge(self, other: FilterResult) -> FilterResult:
        reasons = list(self.reasons) + list(other.reasons)
        return FilterResult(self.approved and other.approved, reasons)


class SpreadFilter:
    """Rejects entries when the spread exceeds the configured maximum."""

    def __init__(self, max_spread_points: float) -> None:
        self.max_spread_points = max_spread_points

    def check(self, spread_points: float) -> FilterResult:
        if spread_points < 0:
            return FilterResult.reject("invalid_spread")
        if spread_points > self.max_spread_points:
            return FilterResult.reject("abnormal_spread")
        return FilterResult.ok()


class SessionFilter:
    """Restricts trading to an allow-list of sessions."""

    def __init__(self, allowed_sessions: set[str] | None = None) -> None:
        self.allowed_sessions = allowed_sessions

    def check(self, session: str) -> FilterResult:
        if self.allowed_sessions is not None and session not in self.allowed_sessions:
            return FilterResult.reject("session_not_allowed")
        return FilterResult.ok()


class VolatilityFilter:
    """Rejects entries when volatility is outside configured bounds."""

    def __init__(self, min_atr: float = 0.0, max_atr: float = float("inf")) -> None:
        self.min_atr = min_atr
        self.max_atr = max_atr

    def check(self, atr: float) -> FilterResult:
        result = FilterResult.ok()
        if atr < self.min_atr:
            result = result.merge(FilterResult.reject("volatility_too_low"))
        if atr > self.max_atr:
            result = result.merge(FilterResult.reject("volatility_too_high"))
        return result


class NewsFilter:
    """Blocks entries around scheduled news events with a fail-safe policy.

    ``failsafe_policy`` = "reject" (default) blocks trading when news data is
    unavailable; "allow" permits trading.
    """

    def __init__(
        self,
        blackout_before_min: int = 30,
        blackout_after_min: int = 30,
        failsafe_policy: str = "reject",
    ) -> None:
        self.blackout_before_min = blackout_before_min
        self.blackout_after_min = blackout_after_min
        self.failsafe_policy = (
            failsafe_policy if failsafe_policy in {"reject", "allow"} else "reject"
        )

    def check(
        self, now: datetime, events: list[dict[str, object]] | None
    ) -> FilterResult:
        if events is None:
            if self.failsafe_policy == "allow":
                return FilterResult.ok()
            return FilterResult.reject("news_unavailable_failsafe")
        for event in events:
            when = event.get("time")
            if not isinstance(when, datetime):
                continue
            start = when - timedelta(minutes=self.blackout_before_min)
            end = when + timedelta(minutes=self.blackout_after_min)
            if start <= now <= end:
                return FilterResult.reject("news_blackout")
        return FilterResult.ok()


class TradingFilter:
    """Composite filter coordinating all pre-trade conditions."""

    def __init__(
        self,
        spread_filter: SpreadFilter,
        session_filter: SessionFilter,
        volatility_filter: VolatilityFilter,
        news_filter: NewsFilter,
    ) -> None:
        self.spread_filter = spread_filter
        self.session_filter = session_filter
        self.volatility_filter = volatility_filter
        self.news_filter = news_filter

    def check(
        self,
        *,
        spread_points: float,
        session: str,
        atr: float,
        now: datetime,
        news_events: list[dict[str, object]] | None = None,
        market_open: bool = True,
        within_trading_hours: bool = True,
    ) -> FilterResult:
        result = FilterResult.ok()
        if not market_open:
            result = result.merge(FilterResult.reject("market_closed"))
        if not within_trading_hours:
            result = result.merge(FilterResult.reject("outside_trading_hours"))
        result = result.merge(self.spread_filter.check(spread_points))
        result = result.merge(self.session_filter.check(session))
        result = result.merge(self.volatility_filter.check(atr))
        result = result.merge(self.news_filter.check(now, news_events))
        return result
