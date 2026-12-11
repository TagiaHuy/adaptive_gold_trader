"""WalkForward - In-sample / out-of-sample validation.

Splits data into in-sample and out-of-sample sets, runs reproducible
walk-forward evaluation, performs parameter sensitivity tests and compares
adaptive against individual strategy performance. Training never uses
future data.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.backtesting.backtest_engine import BacktestEngine, SignalFn
from app.backtesting.performance_analyzer import PerformanceAnalyzer
from app.backtesting.simulated_broker import SimulatedBroker
from app.core.models import Candle


class WalkForward:
    """Provides reproducible in-sample / out-of-sample evaluation."""

    def __init__(
        self,
        broker_factory: Callable[[], SimulatedBroker] | None = None,
        starting_balance: float = 10000.0,
        warmup: int = 30,
    ) -> None:
        self._broker_factory = broker_factory or SimulatedBroker
        self.starting_balance = starting_balance
        self.warmup = warmup

    @staticmethod
    def split(
        candles: list[Candle], in_ratio: float = 0.7
    ) -> tuple[list[Candle], list[Candle]]:
        """Split candles into (in-sample, out-of-sample)."""
        n = int(len(candles) * in_ratio)
        return candles[:n], candles[n:]

    def _run(self, candles: list[Candle], signal_fn: SignalFn) -> list[dict[str, Any]]:
        engine = BacktestEngine(
            self._broker_factory(), self.starting_balance, self.warmup
        )
        return engine.run(candles, signal_fn)

    def run(
        self, candles: list[Candle], signal_fn: SignalFn, in_ratio: float = 0.7
    ) -> dict[str, Any]:
        """Run in-sample and out-of-sample evaluations separately."""
        in_sample, out_sample = self.split(candles, in_ratio)
        in_trades = self._run(in_sample, signal_fn)
        out_trades = self._run(out_sample, signal_fn)
        return {
            "in_sample": PerformanceAnalyzer.analyze(in_trades),
            "out_sample": PerformanceAnalyzer.analyze(out_trades),
            "in_trades": in_trades,
            "out_trades": out_trades,
        }

    def run_windows(
        self,
        candles: list[Candle],
        signal_fn: SignalFn,
        windows: int = 3,
        in_ratio: float = 0.7,
    ) -> dict[str, Any]:
        """Rolling walk-forward: each window is split into IS/OOS.

        Only out-of-sample trades are aggregated; training never sees future
        data. Returns per-window and aggregate out-of-sample metrics.
        """
        total = len(candles)
        seg = total // windows
        oos_trades: list[dict[str, Any]] = []
        per_window: list[dict[str, Any]] = []
        for w in range(windows):
            start = w * seg
            end = total if w == windows - 1 else (w + 1) * seg
            _is_c, oos_c = self.split(candles[start:end], in_ratio)
            window_trades = self._run(oos_c, signal_fn)
            oos_trades.extend(window_trades)
            per_window.append(PerformanceAnalyzer.analyze(window_trades))
        return {
            "windows": per_window,
            "aggregate_out_of_sample": PerformanceAnalyzer.analyze(oos_trades),
            "out_trades": oos_trades,
        }

    def parameter_sensitivity(
        self,
        candles: list[Candle],
        signal_fn_factory: Callable[[float], SignalFn],
        values: list[float],
    ) -> dict[str, dict[str, Any]]:
        """Evaluate a parameter grid reproducibly (on the full dataset)."""
        results: dict[str, dict[str, Any]] = {}
        for value in values:
            trades = self._run(candles, signal_fn_factory(value))
            results[str(value)] = PerformanceAnalyzer.analyze(trades)
        return results

    @staticmethod
    def compare(
        adaptive: dict[str, Any], individual: dict[str, Any]
    ) -> dict[str, float]:
        """Compare adaptive vs individual strategy metrics."""
        return {
            "net_profit_diff": round(
                adaptive.get("net_profit", 0.0) - individual.get("net_profit", 0.0), 4
            ),
            "win_rate_diff": round(
                adaptive.get("win_rate", 0.0) - individual.get("win_rate", 0.0), 4
            ),
            "profit_factor_diff": round(
                adaptive.get("profit_factor", 0.0) - individual.get("profit_factor", 0.0), 4
            ),
        }
