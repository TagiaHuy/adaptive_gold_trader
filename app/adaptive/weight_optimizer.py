"""WeightOptimizer - Performance-based weight optimization for strategies.

Implements configurable initial weights, performance-based weight calculation,
weight smoothing, and enforcement of weight boundaries.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar


class WeightOptimizer:
    """Optimizes strategy weights based on performance data.

    Responsibilities:
    - Implement configurable initial weights
    - Implement performance-based weight calculation
    - Implement weight smoothing
    - Enforce minimum weight of 0.10
    - Enforce maximum weight of 0.60
    - Implement weight normalization
    - Implement update history
    - Prevent uncontrolled weight changes
    """

    # Default configuration parameters
    DEFAULT_CONFIG: ClassVar[dict[str, Any]] = {
        "initial_weights": {},  # Equal weights if not specified
        "weight_smoothing": 0.20,  # 20% smoothing factor
        "min_weight": 0.10,  # Minimum weight (10%)
        "max_weight": 0.60,  # Maximum weight (60%)
        "min_signal_confidence": 0.65,  # Minimum confidence for weight assignment
    }

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = self._merge_config(config or {})
        self._weight_history: list[dict[str, Any]] = []
        self._current_weights: dict[str, float] = {}
        self._last_update: datetime | None = None

    def _merge_config(self, user_config: dict[str, Any]) -> dict[str, Any]:
        """Merge user configuration with defaults."""
        config = self.DEFAULT_CONFIG.copy()
        user_config = {k: v for k, v in user_config.items() if v is not None}
        config.update(user_config)
        return config

    def calculate_weights(
        self,
        performance_data: dict[str, dict[str, float]],
        current_weights: dict[str, float] | None = None,
    ) -> dict[str, float]:
        """Calculate optimized weights based on performance data.

        Args:
            performance_data: Dictionary of strategy name to performance metrics:
                - win_rate: float (0-1)
                - profit_factor: float
                - expectancy: float
            current_weights: Current weights (defaults to initial/equal weights)

        Returns:
            Dictionary of strategy names to new weights (normalized to sum to 1)
        """
        # Initialize weights if not provided
        if current_weights is None:
            current_weights = self._initialize_weights(performance_data)

        # Calculate performance scores for each strategy
        scores = self._calculate_performance_scores(performance_data)

        # Apply weight smoothing (blend old and new weights)
        smoothed_weights = self._apply_smoothing(current_weights, scores)

        # Enforce weight boundaries
        bounded_weights = self._enforce_boundaries(smoothed_weights)

        # Normalize weights to sum to 1
        normalized_weights = self._normalize_weights(bounded_weights)

        # Update history
        self._weight_history.append({
            "weights": dict(normalized_weights),
            "scores": {k: float(v) for k, v in scores.items()},
            "timestamp": datetime.now(UTC),
        })

        self._current_weights = dict(normalized_weights)
        self._last_update = datetime.now(UTC)
        return normalized_weights

    def _initialize_weights(self, performance_data: dict[str, dict[str, float]]) -> dict[str, float]:
        """Initialize weights, either equally or based on prior performance."""
        n_strategies = len(performance_data)
        if not n_strategies:
            return {}

        # Check if prior weights are specified
        if self.config.get("initial_weights"):
            # Use specified initial weights, only for strategies in performance_data
            weights = {}
            for name in performance_data:
                if name in self.config["initial_weights"]:
                    weights[name] = self.config["initial_weights"][name]
                else:
                    weights[name] = 1.0 / n_strategies  # Equal fallback
            # Normalize
            total = sum(weights.values())
            return {k: v / total for k, v in weights.items()}
        else:
            # Equal weights
            return dict.fromkeys(performance_data, 1.0 / n_strategies)

    def _calculate_performance_scores(
        self, performance_data: dict[str, dict[str, float]]
    ) -> dict[str, float]:
        """Calculate performance scores for each strategy.

        Uses a composite score based on win rate, profit factor, and expectancy.
        """
        scores: dict[str, float] = {}
        for name, metrics in performance_data.items():
            # Composite score: weighted combination of metrics
            win_rate = metrics.get("win_rate", 0)
            profit_factor = metrics.get("profit_factor", 1.0)
            expectancy = metrics.get("expectancy", 0)

            # Weighted combination (can be tuned)
            score = (0.5 * win_rate + 
                    0.3 * min(profit_factor / 3.0, 1.0) +  # Normalize profit factor
                    0.2 * min(abs(expectancy), 1.0))  # Normalize expectancy
            scores[name] = max(0, score)  # Ensure non-negative
        return scores

    def _apply_smoothing(
        self, current_weights: dict[str, float], 
        new_scores: dict[str, float]
    ) -> dict[str, float]:
        """Apply smoothing between current and new weights.

        weight_smoothing: 0.20 means 20% of new weight, 80% of old weight
        """
        smoothing = self.config["weight_smoothing"]
        smoothed: dict[str, float] = {}
        for name in set(list(current_weights.keys()) + list(new_scores.keys())):
            old_weight = current_weights.get(name, 0)
            new_score = new_scores.get(name, 0)
            # Blend: new_weight = smoothing * new_score + (1 - smoothing) * old_weight
            smoothed[name] = smoothing * new_score + (1 - smoothing) * old_weight
        return smoothed

    def _enforce_boundaries(self, weights: dict[str, float]) -> dict[str, float]:
        """Enforce minimum and maximum weight constraints.

        Min weight: 0.10 (10%)
        Max weight: 0.60 (60%)
        """
        min_weight = self.config["min_weight"]
        max_weight = self.config["max_weight"]

        bounded: dict[str, float] = {}
        for name, weight in weights.items():
            bounded[name] = max(min_weight, min(max_weight, weight))
        return bounded

    def _normalize_weights(self, weights: dict[str, float]) -> dict[str, float]:
        """Normalize weights so they sum to 1.

        If all weights are 0 after boundary enforcement, use equal weights.
        """
        total = sum(weights.values())
        if total == 0:
            # Equal distribution
            n = len(weights)
            if n > 0:
                return dict.fromkeys(weights, 1.0 / n)
            return {}
        return {name: weight / total for name, weight in weights.items()}

    def get_weight_history(self) -> list[dict[str, Any]]:
        """Return weight update history for auditing/analysis."""
        return self._weight_history

    def get_current_weights(self) -> dict[str, float]:
        """Return the most recent weights."""
        return dict(self._current_weights)


# Export the default config for easy access
DEFAULT_WEIGHT_CONFIG = {
    "weight_smoothing": 0.20,
    "min_weight": 0.10,
    "max_weight": 0.60,
    "min_signal_confidence": 0.65,
}
