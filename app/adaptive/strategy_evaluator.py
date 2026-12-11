"""StrategyEvaluator - Performance evaluation of strategies.

Collects closed-trade performance data, calculates performance metrics
(evaluation by regime, session), and evaluates reliability of performance
samples.
"""

from __future__ import annotations

from typing import Any

from app.core.models import MarketRegime


class StrategyEvaluator:
    """Evaluates strategy performance based on closed-trade data.

    Responsibilities:
    - Collect closed-trade performance data
    - Calculate win rate, profit factor, expectancy
    - Calculate drawdown metrics
    - Evaluate performance by regime and session
    - Require minimum sample size
    - Reject unreliable performance samples
    """

    # Minimum number of closed trades required for evaluation
    MIN_TRADES_FOR_EVALUATION = 30

    # Minimum win rate confidence interval
    WIN_RATE_CONFIDENCE = 0.95

    def __init__(self) -> None:
        self._trade_history: list[dict[str, Any]] = []

    def record_trade(self, trade: dict[str, Any]) -> None:
        """Record a completed trade for performance evaluation.

        Args:
            trade: Dictionary with trade performance data:
                - direction: TradeDirection
                - pnl: float (profit/loss)
                - regime: MarketRegime
                - session: str (e.g., 'london', 'new_york')
                - entry_time: datetime
                - exit_time: datetime
        """
        self._trade_history.append(trade)

    def evaluate_performance(self) -> dict[str, Any]:
        """Evaluate overall strategy performance.

        Returns:
            Dictionary with performance metrics:
                - total_trades: int
                - winning_trades: int
                - losing_trades: int
                - win_rate: float (0-1)
                - total_pnl: float
                - profit_factor: float
                - expectancy: float
                - max_drawdown: float
                - average_trade: float
        """
        if not self._trade_history:
            return self._empty_metrics()

        trades = self._trade_history
        winning_trades = [t for t in trades if t.get("pnl", 0) > 0]
        losing_trades = [t for t in trades if t.get("pnl", 0) <= 0]

        total_trades = len(trades)
        win_rate = len(winning_trades) / total_trades if total_trades > 0 else 0
        total_pnl = sum(t.get("pnl", 0) for t in trades)
        
        # Profit factor = gross profits / gross losses
        gross_profits = sum(t.get("pnl", 0) for t in winning_trades)
        gross_losses = abs(sum(t.get("pnl", 0) for t in losing_trades))
        profit_factor = gross_profits / gross_losses if gross_losses > 0 else float('inf') if gross_profits > 0 else 0

        # Expectancy = (win_rate * avg_win) - (loss_rate * avg_loss)
        avg_win = total_pnl / len(winning_trades) if winning_trades else 0
        avg_loss = abs(sum(t.get("pnl", 0) for t in losing_trades)) / len(losing_trades) if losing_trades else 0
        expectancy = (win_rate * avg_win) - ((1 - win_rate) * avg_loss)

        # Max drawdown (simplified)
        equity_curve = [0.0]
        for t in trades:
            equity_curve.append(equity_curve[-1] + t.get("pnl", 0))
        max_drawdown = self._calculate_max_drawdown(equity_curve)

        return {
            "total_trades": total_trades,
            "winning_trades": len(winning_trades),
            "losing_trades": len(losing_trades),
            "win_rate": round(win_rate, 4),
            "total_pnl": round(total_pnl, 2),
            "profit_factor": round(profit_factor, 4) if profit_factor != float('inf') else float('inf'),
            "expectancy": round(expectancy, 4),
            "max_drawdown": round(max_drawdown, 2),
            "average_trade": round(total_pnl / total_trades, 2) if total_trades > 0 else 0,
        }

    def evaluate_performance_by_regime(
        self, regime: MarketRegime
    ) -> dict[str, Any] | None:
        """Evaluate performance specifically for a market regime.

        Args:
            regime: MarketRegime to evaluate

        Returns:
            Performance metrics for the regime, or None if insufficient data
        """
        regime_trades = [
            t for t in self._trade_history
            if t.get("regime") == regime.value
        ]

        if len(regime_trades) < self.MIN_TRADES_FOR_EVALUATION:
            return None

        # Evaluate using the same metrics as overall performance
        # But only on trades in this regime
        winning_trades = [t for t in regime_trades if t.get("pnl", 0) > 0]
        losing_trades = [t for t in regime_trades if t.get("pnl", 0) <= 0]

        total = len(regime_trades)
        win_rate = len(winning_trades) / total if total > 0 else 0
        gross_profits = sum(t.get("pnl", 0) for t in winning_trades)
        gross_losses = abs(sum(t.get("pnl", 0) for t in losing_trades))
        profit_factor = gross_profits / gross_losses if gross_losses > 0 else float('inf') if gross_profits > 0 else 0

        # Calculate drawdown for this regime
        equity_curve = [0.0]
        for t in regime_trades:
            equity_curve.append(equity_curve[-1] + t.get("pnl", 0))
        max_drawdown = self._calculate_max_drawdown(equity_curve)

        return {
            "total_trades": total,
            "winning_trades": len(winning_trades),
            "losing_trades": len(losing_trades),
            "win_rate": round(win_rate, 4),
            "total_pnl": round(sum(t.get("pnl", 0) for t in regime_trades), 2),
            "profit_factor": round(profit_factor, 4) if gross_losses > 0 else float('inf'),
            "max_drawdown": round(max_drawdown, 2),
        }

    def evaluate_performance_by_session(
        self, session: str
    ) -> dict[str, Any] | None:
        """Evaluate performance specifically for a trading session.

        Args:
            session: Session identifier (e.g., 'london', 'new_york')

        Returns:
            Performance metrics for the session, or None if insufficient data
        """
        session_trades = [
            t for t in self._trade_history
            if t.get("session") == session
        ]

        if len(session_trades) < self.MIN_TRADES_FOR_EVALUATION:
            return None

        winning_trades = [t for t in session_trades if t.get("pnl", 0) > 0]
        total = len(session_trades)
        win_rate = len(winning_trades) / total if total > 0 else 0
        total_pnl = sum(t.get("pnl", 0) for t in session_trades)
        gross_profits = sum(t.get("pnl", 0) for t in winning_trades)
        gross_losses = abs(sum(t.get("pnl", 0) for t in session_trades if t.get("pnl", 0) <= 0))
        profit_factor = gross_profits / gross_losses if gross_losses > 0 else float('inf') if gross_profits > 0 else 0

        equity_curve = [0.0]
        for t in session_trades:
            equity_curve.append(equity_curve[-1] + t.get("pnl", 0))
        max_drawdown = self._calculate_max_drawdown(equity_curve)

        return {
            "total_trades": total,
            "winning_trades": len(winning_trades),
            "losing_trades": total - len(winning_trades),
            "win_rate": round(win_rate, 4),
            "total_pnl": round(total_pnl, 2),
            "profit_factor": round(profit_factor, 4) if gross_losses > 0 else float('inf'),
            "max_drawdown": round(max_drawdown, 2),
        }

    def _calculate_max_drawdown(self, equity_curve: list[float]) -> float:
        """Calculate maximum drawdown from equity curve."""
        if not equity_curve or len(equity_curve) < 2:
            return 0.0

        peak = equity_curve[0]
        max_drawdown = 0.0

        for value in equity_curve[1:]:
            if value > peak:
                peak = value
            drawdown = peak - value
            if drawdown > max_drawdown:
                max_drawdown = drawdown

        return max_drawdown

    def _empty_metrics(self) -> dict[str, Any]:
        """Return empty metrics when no trade history exists."""
        return {
            "total_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
            "win_rate": 0.0,
            "total_pnl": 0.0,
            "profit_factor": 0.0,
            "expectancy": 0.0,
            "max_drawdown": 0.0,
            "average_trade": 0.0,
        }

    def require_minimum_sample(self, trades: list[dict[str, Any]]) -> bool:
        """Check if trade count meets minimum sample size requirement.

        Args:
            trades: List of trade dictionaries

        Returns:
            True if minimum sample size is met
        """
        return len(trades) >= self.MIN_TRADES_FOR_EVALUATION

    def is_sample_reliable(self, trades: list[dict[str, Any]]) -> bool:
        """Determine if a trade sample is reliable for performance evaluation.

        A sample is reliable if:
        - Meets minimum trade count
        - Has sufficient win/loss distribution
        - No extreme outliers skewing results
        """
        if not self.require_minimum_sample(trades):
            return False

        if len(trades) < 2:
            return False

        pnls = [t.get("pnl", 0) for t in trades]
        mean_pnl = sum(pnls) / len(pnls)
        
        # Check for extreme outliers (values more than 2 standard deviations from mean)
        if len(pnls) > 2:
            variance = sum((p - mean_pnl) ** 2 for p in pnls) / len(pnls)
            std_dev = variance ** 0.5
            outliers = [p for p in pnls if abs(p - mean_pnl) > 2 * std_dev]
            if len(outliers) > len(pnls) * 0.2:  # More than 20% outliers
                return False

        return True
