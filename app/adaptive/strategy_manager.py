"""StrategyManager - Coordinates strategy selection, evaluation, and weighting.

Coordinates the selector, evaluator and weight optimizer to implement
regime-aware selection, performance-based weighting, strategy-switch cooldown,
selection recording and adaptive-state exposure.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

from app.adaptive.strategy_evaluator import StrategyEvaluator
from app.adaptive.strategy_selector import StrategySelector
from app.adaptive.weight_optimizer import WeightOptimizer
from app.core.models import MarketRegime, TradingStyle


class StrategyManager:
    """Coordinates the adaptive strategy components."""

    CONFIG: ClassVar[dict[str, Any]] = {
        "min_closed_trades": 30,
        "weight_smoothing": 0.20,
        "min_weight": 0.10,
        "max_weight": 0.60,
        "min_signal_confidence": 0.65,
        "strategy_switch_cooldown_minutes": 15,
        "min_regime_confidence": 0.60,
    }

    def __init__(self) -> None:
        self._strategy_selector = StrategySelector()
        self._strategy_evaluator = StrategyEvaluator()
        self._strategy_optimizer = WeightOptimizer(self.CONFIG)
        self._weights: dict[str, float] = {}
        self._last_switch: datetime | None = None
        self._selection_history: list[dict[str, Any]] = []
        self._weight_history: list[dict[str, Any]] = []
        self._min_regime_confidence = float(self.CONFIG["min_regime_confidence"])

    def update(
        self,
        regime: MarketRegime,
        trading_style: TradingStyle | str,
        trade_history: list[dict[str, Any]],
        current_weights: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        """Update the adaptive state and return the current recommendation."""
        for trade in trade_history:
            self._strategy_evaluator.record_trade(trade)
        performance = self._strategy_evaluator.evaluate_performance()

        style_enum = self._normalize_style(trading_style)
        available = set(StrategySelector.STRATEGY_METADATA.keys())
        selected = self._strategy_selector.select_strategies(
            regime, style_enum, available, {}
        )

        base_weights = current_weights or self._weights or None
        weights = self._strategy_optimizer.calculate_weights(
            self._get_performance_metrics(), base_weights
        )

        cooldown_remaining = self._switch_cooldown_remaining()
        self._weights = weights

        self._selection_history.append(
            {
                "regime": regime.value,
                "trading_style": style_enum.value,
                "selected": set(selected),
                "weights": dict(weights),
                "performance": performance,
                "timestamp": datetime.now(UTC),
            }
        )
        self._weight_history.append(
            {"weights": dict(weights), "timestamp": datetime.now(UTC)}
        )
        self._selection_history = self._selection_history[-50:]
        self._weight_history = self._weight_history[-50:]

        return self._adaptive_state(selected, weights, regime, cooldown_remaining)

    @staticmethod
    def _normalize_style(trading_style: TradingStyle | str) -> TradingStyle:
        if isinstance(trading_style, TradingStyle):
            return trading_style
        try:
            return TradingStyle(str(trading_style).lower())
        except ValueError:
            return TradingStyle.ADAPTIVE

    def _get_performance_metrics(self) -> dict[str, dict[str, float]]:
        """Return per-strategy metrics derived from the aggregate evaluator.

        Per-strategy attribution is not yet tracked, so aggregate metrics are
        applied to each registered strategy to keep weighting deterministic.
        """
        perf = self._strategy_evaluator.evaluate_performance()
        if perf.get("total_trades", 0) == 0:
            neutral = {"win_rate": 0.0, "profit_factor": 1.0, "expectancy": 0.0}
            return {
                name: dict(neutral) for name in StrategySelector.STRATEGY_METADATA
            }
        profit_factor = perf.get("profit_factor", 0.0)
        pf = 3.0 if profit_factor == float("inf") else float(profit_factor)
        metrics = {
            "win_rate": float(perf.get("win_rate", 0.0)),
            "profit_factor": pf,
            "expectancy": float(perf.get("expectancy", 0.0)),
        }
        return {name: dict(metrics) for name in StrategySelector.STRATEGY_METADATA}

    def _switch_cooldown_remaining(self) -> float:
        """Return minutes remaining before another switch is allowed."""
        cooldown_minutes = float(self.CONFIG["strategy_switch_cooldown_minutes"])
        if self._last_switch is None:
            return 0.0
        elapsed = (datetime.now(UTC) - self._last_switch).total_seconds() / 60.0
        remaining = cooldown_minutes - elapsed
        return max(0.0, remaining)

    def record_switch(self) -> None:
        """Record that a strategy switch occurred (starts the cooldown)."""
        self._last_switch = datetime.now(UTC)

    def set_regime_confidence(self, confidence: float) -> None:
        """Set the minimum regime-confidence threshold used for selection."""
        self._min_regime_confidence = max(0.0, min(1.0, confidence))

    def get_adaptive_state(self) -> dict[str, Any]:
        """Return the current adaptive state."""
        return {
            "selected_strategies": set(self._weights.keys()),
            "weights": dict(self._weights),
            "switch_cooldown_remaining": round(self._switch_cooldown_remaining(), 1),
            "min_regime_confidence": self._min_regime_confidence,
        }

    def _adaptive_state(
        self,
        selected: set[str],
        weights: dict[str, float],
        regime: MarketRegime,
        cooldown_remaining: float,
    ) -> dict[str, Any]:
        return {
            "selected_strategies": selected,
            "weights": {k: round(v, 4) for k, v in weights.items()},
            "regime": regime.value,
            "switch_cooldown_remaining": round(cooldown_remaining, 1),
            "min_weight": self.CONFIG["min_weight"],
            "max_weight": self.CONFIG["max_weight"],
            "min_signal_confidence": self.CONFIG["min_signal_confidence"],
            "min_regime_confidence": self._min_regime_confidence,
        }

    def get_performance_summary(self) -> dict[str, Any]:
        """Return a performance summary for dashboards and audits."""
        perf = self._strategy_evaluator.evaluate_performance()
        return {
            "total_trades": perf.get("total_trades", 0),
            "win_rate": perf.get("win_rate", 0),
            "profit_factor": perf.get("profit_factor", 0),
            "max_drawdown": perf.get("max_drawdown", 0),
            "selected_strategies": list(self._weights.keys()),
            "total_strategies": len(self._weights),
        }
