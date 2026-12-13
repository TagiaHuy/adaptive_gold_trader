"""StrategySelector - Regime-aware strategy selection.

Implements strategy applicability checks, regime-to-strategy mapping,
trading style to timeframe profiling, exclusion of incompatible strategies,
and deterministic selection.
"""

from __future__ import annotations

from typing import Any, ClassVar

from app.core.models import MarketRegime, TradingStyle
from app.strategies.strategy_base import BaseStrategy


class StrategySelector:
    """Selects applicable strategies based on market regime and trading style.

    Responsibilities:
    - Map regimes to applicable strategies
    - Map trading styles to timeframe profiles
    - Exclude incompatible strategies
    - Select applicable strategies
    - Implement deterministic selection
    """

    # Regime to strategy mapping
    # Each regime maps to a set of strategy names that are applicable.
    # Broadened for testing: all four strategies are eligible in every regime.
    REGIME_STRATEGY_MAP: ClassVar[dict[MarketRegime, set[str]]] = {
        MarketRegime.TRENDING_UP: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
        },
        MarketRegime.TRENDING_DOWN: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
        },
        MarketRegime.RANGING: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
            "CounterTrendStrategy",
        },
        MarketRegime.HIGH_VOLATILITY: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
        },
        MarketRegime.LOW_VOLATILITY: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
            "CounterTrendStrategy",
        },
        MarketRegime.BREAKOUT: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
        },
        MarketRegime.UNCERTAIN: {
            "TrendFollowingStrategy", "MomentumStrategy",
            "MeanReversionStrategy", "BreakoutStrategy", "ScalpingStrategy",
        },
    }

    # Trading style to timeframe profile mapping
    STYLE_TIMEFRAME_MAP: ClassVar[dict[TradingStyle, set[str]]] = {
        TradingStyle.SCALPING: {"M1", "M5"},
        TradingStyle.INTRADAY: {"M15", "H1"},
        TradingStyle.SWING: {"H4", "D1"},
        TradingStyle.ADAPTIVE: {"M1", "M5", "H1", "H4", "D1"},
    }

    # Incompatible strategy pairs (strategies that shouldn't run simultaneously).
    # Cleared for testing so all four strategies can generate signals.
    INCOMPATIBLE_PAIRS: ClassVar[dict[tuple[str, str], bool]] = {}

    def __init__(self) -> None:
        self._selected_strategies: set[str] = set()
        self._last_selection_reason: dict[str, Any] | None = None

    def select_strategies(
        self,
        regime: MarketRegime,
        trading_style: TradingStyle,
        available_strategies: set[str],
        all_strategies: dict[str, BaseStrategy],
    ) -> set[str]:
        """Select applicable strategies for the given regime and style.

        Args:
            regime: Current market regime
            trading_style: Current trading style
            available_strategies: Strategies available for trading
            all_strategies: All registered strategy instances

        Returns:
            Set of strategy names selected for trading
        """
        # Start with strategies applicable to this regime
        regime_applicable = self._get_regime_applicable_strategies(regime)

        # Filter by available strategies
        candidates = regime_applicable & available_strategies

        # Filter by trading style timeframe compatibility
        style_compatible = self._filter_by_timeframe(candidates, trading_style)

        # Exclude incompatible strategy pairs
        selected = self._exclude_incompatible(style_compatible)

        # Update last selection reason for auditing
        self._last_selection_reason = {
            "regime": regime.value,
            "trading_style": trading_style.value,
            "regime_applicable": regime_applicable,
            "style_compatible": style_compatible,
            "selected": selected,
        }

        return selected

    def _get_regime_applicable_strategies(self, regime: MarketRegime) -> set[str]:
        """Get strategies applicable to the given regime."""
        applicable = self.REGIME_STRATEGY_MAP.get(regime, set())
        # Return all registered strategies if no specific mapping
        return applicable

    def _filter_by_timeframe(
        self, candidates: set[str], trading_style: TradingStyle
    ) -> set[str]:
        """Filter strategies by trading style timeframe compatibility."""
        style_timeframes = self.STYLE_TIMEFRAME_MAP.get(trading_style, set())
        compatible: set[str] = set()
        for strategy_name in candidates:
            meta = self.STRATEGY_METADATA.get(strategy_name, {})
            typical = set(meta.get("typical_timeframes", []))
            if not typical or (typical & style_timeframes):
                compatible.add(strategy_name)
        return compatible

    def _exclude_incompatible(self, candidates: set[str]) -> set[str]:
        """Exclude strategies that are incompatible with each other.

        Prevents running strategies that would create conflicting signals.
        """
        filtered = set()
        for strategy_name in candidates:
            incompatible = False
            for other_name in candidates:
                if strategy_name != other_name:
                    pair = (strategy_name, other_name)
                    reverse_pair = (other_name, strategy_name)
                    if pair in self.INCOMPATIBLE_PAIRS or reverse_pair in self.INCOMPATIBLE_PAIRS:
                        incompatible = True
                        break
            if not incompatible:
                filtered.add(strategy_name)
        return filtered

    def get_selection_reason(self) -> dict[str, Any] | None:
        """Return the reason for the last selection for auditing purposes."""
        return self._last_selection_reason

    def get_applicable_strategies(
        self, regime: MarketRegime, trading_style: TradingStyle
    ) -> dict[str, dict[str, Any]]:
        """Return detailed information about applicable strategies.

        Args:
            regime: Market regime
            trading_style: Trading style

        Returns:
            Dictionary of strategy names to applicability info
        """
        result = {}
        for strategy_name in self.REGIME_STRATEGY_MAP.get(regime, set()):
            if strategy_name in self.STRATEGY_METADATA:
                result[strategy_name] = self.STRATEGY_METADATA[strategy_name]
        return result

    # Class-level metadata for strategies
    STRATEGY_METADATA: ClassVar[dict[str, dict[str, Any]]] = {
        "TrendFollowingStrategy": {
            "style": "trend_following",
            "description": "Trend following using EMA crossovers",
            "typical_timeframes": ["H1", "H4", "D1"],
        },
        "MeanReversionStrategy": {
            "style": "mean_reversion",
            "description": "Mean reversion using RSI and Bollinger Bands",
            "typical_timeframes": ["M15", "H1", "H4"],
        },
        "BreakoutStrategy": {
            "style": "breakout",
            "description": "Breakout confirmation with ATR",
            "typical_timeframes": ["M1", "M5", "H1"],
        },
        "MomentumStrategy": {
            "style": "momentum",
            "description": "Momentum using RSI and MACD",
            "typical_timeframes": ["M5", "H1", "H4"],
        },
        "ScalpingStrategy": {
            "style": "scalping",
            "description": "Fast EMA crossover scalping with ATR stops",
            "typical_timeframes": ["M1", "M5"],
        },
    }
