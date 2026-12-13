"""StrategyRegistry - Register and manage all trading strategies.

Registers all four strategies, enables/disables via configuration,
provides retrieval by name, validates initialization, and prevents
duplicate registrations.
"""

from __future__ import annotations

from typing import Dict, Optional, List

from app.strategies.strategy_base import BaseStrategy
from app.strategies.trend_following import TrendFollowingStrategy
from app.strategies.mean_reversion import MeanReversionStrategy
from app.strategies.breakout import BreakoutStrategy
from app.strategies.momentum import MomentumStrategy
from app.strategies.scalping import ScalpingStrategy
from app.strategies.counter_trend import CounterTrendStrategy


class StrategyRegistry:
    """Registry for managing trading strategies.

    Responsibilities:
    - Register all four strategies
    - Enable/disable strategies through configuration
    - Retrieve strategies by name
    - Validate strategy initialization
    - Prevent duplicate registrations
    """

    def __init__(self) -> None:
        self._strategies: Dict[str, BaseStrategy] = {}
        self._initialized = False
        self._register_all()

    def _register_all(self) -> None:
        """Register all four strategies."""
        # Register TrendFollowingStrategy
        self.register(TrendFollowingStrategy())

        # Register MeanReversionStrategy
        self.register(MeanReversionStrategy())

        # Register BreakoutStrategy
        self.register(BreakoutStrategy())

        # Register MomentumStrategy
        self.register(MomentumStrategy())

        # Register ScalpingStrategy
        self.register(ScalpingStrategy())

        # Register CounterTrendStrategy
        self.register(CounterTrendStrategy())

        self._initialized = True

    def register(self, strategy: BaseStrategy) -> bool:
        """Register a strategy.

        Args:
            strategy: Strategy instance to register.

        Returns:
            True if successfully registered, False if duplicate.
        """
        name = strategy.name
        if name in self._strategies:
            return False  # Duplicate registration
        self._strategies[name] = strategy
        return True

    def unregister(self, name: str) -> bool:
        """Unregister a strategy.

        Args:
            name: Strategy name to unregister.

        Returns:
            True if successfully unregistered, False if not found.
        """
        if name in self._strategies:
            del self._strategies[name]
            return True
        return False

    def enable(self, name: str) -> bool:
        """Enable a strategy.

        Args:
            name: Strategy name to enable.

        Returns:
            True if successfully enabled, False if not found.
        """
        if name in self._strategies:
            self._strategies[name].enabled = True
            return True
        return False

    def disable(self, name: str) -> bool:
        """Disable a strategy.

        Args:
            name: Strategy name to disable.

        Returns:
            True if successfully disabled, False if not found.
        """
        if name in self._strategies:
            self._strategies[name].enabled = False
            return True
        return False

    def get(self, name: str) -> Optional[BaseStrategy]:
        """Retrieve a strategy by name.

        Args:
            name: Strategy name.

        Returns:
            Strategy instance or None if not found.
        """
        return self._strategies.get(name)

    def get_all(self) -> Dict[str, BaseStrategy]:
        """Return all registered strategies.

        Returns:
            Dictionary of strategy names to strategy instances.
        """
        return self._strategies.copy()

    def get_enabled(self) -> Dict[str, BaseStrategy]:
        """Return only enabled strategies.

        Returns:
            Dictionary of enabled strategy names to instances.
        """
        return {name: s for name, s in self._strategies.items() if s.enabled}

    def validate_initialization(self) -> bool:
        """Validate that all strategies are properly initialized.

        Returns:
            True if all strategies are initialized and valid.
        """
        if not self._initialized:
            return False
        for name, strategy in self._strategies.items():
            if not hasattr(strategy, "name") or strategy.name is None:
                return False
        return True

    def get_strategy_names(self) -> List[str]:
        """Return list of registered strategy names.

        Returns:
            List of strategy names.
        """
        return list(self._strategies.keys())

    def get_strategy_info(self) -> Dict[str, dict[str, Any]]:
        """Return strategy information for all registered strategies.

        Returns:
            Dictionary of strategy names to metadata dicts.
        """
        info = {}
        for name, strategy in self._strategies.items():
            info[name] = strategy.get_strategy_metadata()
        return info
