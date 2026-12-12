"""StopManager - Stop-loss and take-profit validation.

Validates mandatory stop loss, BUY/SELL stop placement, minimum stop
distance, freeze-level restrictions and the reward/risk ratio. Returns a
list of rejection reasons (empty means valid).
"""

from __future__ import annotations

from app.core.models import TradeDirection


class StopManager:
    """Validates protective stop and target placement."""

    def __init__(
        self,
        min_reward_risk: float = 1.5,
        stop_level_points: float = 0.0,
        freeze_level_points: float = 0.0,
        point: float = 0.01,
    ) -> None:
        self.min_reward_risk = min_reward_risk
        self.stop_level_points = stop_level_points
        self.freeze_level_points = freeze_level_points
        self.point = point

    def validate(
        self,
        direction: TradeDirection,
        entry: float,
        stop_loss: float | None,
        take_profit: float | None,
        *,
        point: float | None = None,
        stop_level_points: float | None = None,
        freeze_level_points: float | None = None,
        min_reward_risk: float | None = None,
    ) -> list[str]:
        """Return rejection reasons for the stop/target placement."""
        reasons: list[str] = []
        if stop_loss is None or stop_loss <= 0:
            return ["missing_stop_loss"]

        p = self.point if point is None else point
        sl_pts = self.stop_level_points if stop_level_points is None else stop_level_points
        fz_pts = (
            self.freeze_level_points
            if freeze_level_points is None
            else freeze_level_points
        )
        min_dist = sl_pts * p
        freeze_dist = fz_pts * p

        risk = abs(entry - stop_loss)
        if direction == TradeDirection.BUY:
            if stop_loss >= entry:
                reasons.append("buy_stop_above_entry")
            elif risk < min_dist:
                reasons.append("stop_too_close")
        elif direction == TradeDirection.SELL:
            if stop_loss <= entry:
                reasons.append("sell_stop_below_entry")
            elif risk < min_dist:
                reasons.append("stop_too_close")

        if freeze_dist > 0 and 0 < risk < freeze_dist:
            reasons.append("within_freeze_level")

        min_rr = self.min_reward_risk if min_reward_risk is None else min_reward_risk
        if take_profit is not None:
            reward = abs(take_profit - entry)
            if risk <= 0:
                reasons.append("invalid_risk")
            elif reward / risk < min_rr:
                reasons.append("reward_risk_too_low")

        return reasons
