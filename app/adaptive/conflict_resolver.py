"""ConflictResolver - Conflict resolution for conflicting BUY/SELL signals.

Implements detection of conflicting BUY and SELL signals,
comparison of applicable signal confidence,
evaluation of strategy applicability,
deterministic conflict resolution,
rejection of ambiguous conflicts,
prevention of duplicate exposure from equivalent signals.
"""

from __future__ import annotations

from typing import Any

from app.core.models import TradeDirection


class ConflictResolver:
    """Resolves conflicting BUY and SELL signals from strategies.

    Responsibilities:
    - Detect conflicting BUY and SELL signals
    - Compare applicable signal confidence
    - Evaluate strategy applicability
    - Resolve conflicts deterministically
    - Reject ambiguous conflicts when appropriate
    - Prevent duplicate exposure from equivalent signals
    """

    # Conflict resolution priority
    CONFLICT_PRIORITY = "highest_confidence"  # or "most_applicable", "recent"

    # Minimum confidence threshold for signal consideration
    MIN_CONFIDENCE = 0.65

    # Maximum allowed simultaneous directional exposure
    MAX_DIRECTIONAL_EXPOSURE = 1  # Only one direction at a time

    def __init__(self) -> None:
        self._last_resolution: dict[str, Any] | None = None

    def resolve_conflict(
        self,
        buy_signal: dict[str, Any],
        sell_signal: dict[str, Any],
        available_strategies: set[str],
        strategy_applicability: dict[str, bool],
    ) -> dict[str, Any]:
        """Resolve a conflicting BUY/SELL signal pair.

        Args:
            buy_signal: Dictionary with buy signal details
            sell_signal: Dictionary with sell signal details
            available_strategies: Strategies currently available
            strategy_applicability: Strategy applicability dict

        Returns:
            Resolution dict with:
                - direction: TradeDirection or 'none'
                - confidence: float
                - reason: str
                - selected_strategy: str | None
        """
        # Filter signals by confidence threshold
        buy_confirmed = buy_signal.get("confidence", 0) >= self.MIN_CONFIDENCE
        sell_confirmed = sell_signal.get("confidence", 0) >= self.MIN_CONFIDENCE

        # If only one side has sufficient confidence, use that
        if buy_confirmed and not sell_confirmed:
            return self._select_direction(TradeDirection.BUY, buy_signal, "only_buy_side")
        if sell_confirmed and not buy_confirmed:
            return self._select_direction(TradeDirection.SELL, sell_signal, "only_sell_side")

        # Both sides have sufficient confidence - need resolution
        # Compare confidence levels
        buy_conf = buy_signal.get("confidence", 0)
        sell_conf = sell_signal.get("confidence", 0)

        # Determine resolution based on priority
        if buy_conf > sell_conf:
            # BUY has higher confidence
            resolution = self._select_direction(TradeDirection.BUY, buy_signal, "higher_buy_confidence")
        elif sell_conf > buy_conf:
            # SELL has higher confidence
            resolution = self._select_direction(TradeDirection.SELL, sell_signal, "higher_sell_confidence")
        elif buy_conf == sell_conf:
            # Equal confidence - use strategy applicability
            resolution = self._resolve_by_applicability(buy_signal, sell_signal, strategy_applicability)
        else:
            # Fallback - no trade
            resolution = self._select_direction(None, None, "no_confidence")

        # Update last resolution for auditing
        self._last_resolution = {
            "buy_confidence": buy_conf,
            "sell_confidence": sell_conf,
            "direction": resolution["direction"],
            "reason": resolution["reason"],
            "selected_strategy": resolution.get("selected_strategy"),
        }

        return resolution

    def _select_direction(
        self, direction: TradeDirection | None, signal: dict[str, Any] | None, reason: str
    ) -> dict[str, Any]:
        """Create a resolution for a single direction.

        Args:
            direction: TradeDirection.BUY, TradeDirection.SELL, or None
            signal: The signal dict that prompted this direction
            reason: Human-readable reason for the resolution

        Returns:
            Resolution dict
        """
        confidence = signal.get("confidence", self.MIN_CONFIDENCE) if signal else self.MIN_CONFIDENCE

        return {
            "direction": direction,
            "confidence": confidence,
            "reason": reason,
            "selected_strategy": signal.get("metadata", {}).get("strategy_name") if signal else None,
        }

    def _resolve_by_applicability(
        self, buy_signal: dict[str, Any], sell_signal: dict[str, Any],
        strategy_applicability: dict[str, bool],
    ) -> dict[str, Any]:
        """Resolve conflict based on strategy applicability.

        Prefer the direction from a strategy that's currently applicable.
        """
        buy_applicable = strategy_applicability.get("buy", False)
        sell_applicable = strategy_applicability.get("sell", False)

        if buy_applicable and not sell_applicable:
            return self._select_direction(TradeDirection.BUY, buy_signal, "buy_applicable")
        elif sell_applicable and not buy_applicable:
            return self._select_direction(TradeDirection.SELL, sell_signal, "sell_applicable")
        elif buy_applicable and sell_applicable:
            # Both applicable - use confidence comparison
            buy_conf = buy_signal.get("confidence", 0)
            sell_conf = sell_signal.get("confidence", 0)
            if buy_conf > sell_conf:
                return self._select_direction(TradeDirection.BUY, buy_signal, "both_applicable_buy_higher")
            elif sell_conf > buy_conf:
                return self._select_direction(TradeDirection.SELL, sell_signal, "both_applicable_sell_higher")
            else:
                # Equal confidence - no trade to avoid overtrading
                return self._select_direction(None, None, "both_applicable_equal_confidence")
        else:
            # Neither applicable - no trade
            return self._select_direction(None, None, "neither_applicable")

    def check_duplicate_exposure(
        self, existing_positions: list[dict[str, Any]], 
        new_signal: dict[str, Any]
    ) -> bool:
        """Check if new signal would create duplicate exposure.

        Args:
            existing_positions: List of currently open positions
            new_signal: The new signal to check

        Returns:
            True if the signal would create duplicate exposure
        """
        new_direction = new_signal.get("direction")
        if not new_direction:
            return False

        for pos in existing_positions:
            if pos.get("direction") == new_direction:
                # Check if it's the same strategy/signal
                pos_strategy = pos.get("strategy_name")
                sig_strategy = new_signal.get("metadata", {}).get("strategy_name")
                if pos_strategy == sig_strategy:
                    # Same strategy - check if size is significantly different
                    pos_size = pos.get("size", 1)
                    sig_size = new_signal.get("size", 1) or 1
                    # If sizes are within 20%, consider it duplicate
                    if abs(pos_size - sig_size) / max(pos_size, sig_size) < 0.2:
                        return True

        return False

    def get_resolution_reason(self) -> dict[str, Any] | None:
        """Return the reason for the last resolution."""
        return self._last_resolution
