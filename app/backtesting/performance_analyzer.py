"""PerformanceAnalyzer - Backtest performance metrics.

Computes net profit after costs, drawdown, profit factor, win rate,
expectancy, average holding time and trade count, with slicing by regime,
session and spread (transaction cost).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


class PerformanceAnalyzer:
    """Aggregates metrics from a list of closed-trade dicts."""

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {
            "num_trades": 0, "net_profit": 0.0, "win_rate": 0.0,
            "profit_factor": 0.0, "expectancy": 0.0,
            "max_drawdown": 0.0, "max_drawdown_pct": 0.0,
            "avg_holding_seconds": 0.0,
        }

    @staticmethod
    def analyze(
        trades: list[dict[str, Any]], extra_cost_per_trade: float = 0.0
    ) -> dict[str, Any]:
        if not trades:
            return PerformanceAnalyzer._empty()

        pnls = [float(t.get("pnl", 0.0)) - extra_cost_per_trade for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        num = len(pnls)
        net_profit = sum(pnls)
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        if gross_loss > 0:
            profit_factor = gross_profit / gross_loss
        else:
            profit_factor = float("inf") if gross_profit > 0 else 0.0

        equity = 0.0
        peak = 0.0
        max_dd = 0.0
        max_dd_pct = 0.0
        for pnl in pnls:
            equity += pnl
            peak = max(peak, equity)
            dd = peak - equity
            max_dd = max(max_dd, dd)
            if peak > 0:
                max_dd_pct = max(max_dd_pct, dd / peak * 100.0)

        holding = []
        for t in trades:
            ot, ct = t.get("open_time"), t.get("close_time")
            if isinstance(ot, datetime) and isinstance(ct, datetime):
                holding.append((ct - ot).total_seconds())
        avg_holding = sum(holding) / len(holding) if holding else 0.0

        mean = net_profit / num
        variance = sum((p - mean) ** 2 for p in pnls) / max(1, num - 1)
        std = variance ** 0.5
        sharpe = mean / std if std > 0 else 0.0
        return_on_dd = net_profit / max_dd if max_dd > 0 else 0.0

        return {
            "num_trades": num,
            "net_profit": round(net_profit, 4),
            "win_rate": round(len(wins) / num, 4),
            "profit_factor": round(profit_factor, 4) if profit_factor != float("inf") else float("inf"),
            "expectancy": round(net_profit / num, 4),
            "max_drawdown": round(max_dd, 4),
            "max_drawdown_pct": round(max_dd_pct, 4),
            "avg_holding_seconds": round(avg_holding, 2),
            "profit_std": round(std, 4),
            "sharpe_ratio": round(sharpe, 4),
            "return_on_max_drawdown": round(return_on_dd, 4),
        }

    @staticmethod
    def by_regime(trades: list[dict[str, Any]], regime: str) -> dict[str, Any] | None:
        subset = [t for t in trades if t.get("regime") == regime]
        return PerformanceAnalyzer.analyze(subset) if subset else None

    @staticmethod
    def by_session(trades: list[dict[str, Any]], session: str) -> dict[str, Any] | None:
        subset = [t for t in trades if t.get("session") == session]
        return PerformanceAnalyzer.analyze(subset) if subset else None

    @staticmethod
    def under_spread(
        trades: list[dict[str, Any]], spread_cost_per_trade: float
    ) -> dict[str, Any]:
        return PerformanceAnalyzer.analyze(trades, extra_cost_per_trade=spread_cost_per_trade)
