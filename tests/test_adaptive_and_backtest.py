"""Unit tests: adaptive weighting/selection and backtesting."""

from __future__ import annotations

from _helpers import rising, zigzag
import pytest

from app.adaptive.strategy_selector import StrategySelector
from app.adaptive.weight_optimizer import WeightOptimizer
from app.backtesting.backtest_engine import BacktestEngine
from app.backtesting.performance_analyzer import PerformanceAnalyzer
from app.backtesting.simulated_broker import SimulatedBroker
from app.backtesting.walk_forward import WalkForward
from app.core.models import Candle, MarketRegime, TradeDirection, TradingStyle
from app.strategies.trend_following import TrendFollowingStrategy


def test_weight_normalization() -> None:
    optimizer = WeightOptimizer(
        {"weight_smoothing": 0.2, "min_weight": 0.1, "max_weight": 0.6}
    )
    weights = optimizer.calculate_weights(
        {
            "A": {"win_rate": 0.6, "profit_factor": 2.0, "expectancy": 0.1},
            "B": {"win_rate": 0.4, "profit_factor": 1.2, "expectancy": 0.02},
        }
    )
    assert set(weights) == {"A", "B"}
    assert sum(weights.values()) == pytest.approx(1.0, abs=1e-6)
    assert all(0.1 <= w <= 0.6 + 1e-9 for w in weights.values())


def test_strategy_selection_trending() -> None:
    selector = StrategySelector()
    selected = selector.select_strategies(
        MarketRegime.TRENDING_UP,
        TradingStyle.INTRADAY,
        {"TrendFollowingStrategy", "MomentumStrategy",
         "MeanReversionStrategy", "BreakoutStrategy"},
        {},
    )
    assert selected
    assert selected <= {"TrendFollowingStrategy", "MomentumStrategy"}


def test_strategy_signal_generation_returns_optional() -> None:
    candles = rising(60)
    signal = TrendFollowingStrategy().generate_signal(candles[-1], {"M1": candles}, None)
    assert signal is None or isinstance(signal, dict)


def test_performance_analyzer() -> None:
    trades = [{"pnl": 5.0}, {"pnl": -3.0}, {"pnl": 2.0}]
    metrics = PerformanceAnalyzer.analyze(trades)
    assert metrics["num_trades"] == 3
    assert metrics["net_profit"] == pytest.approx(4.0)


def test_backtest_no_lookahead() -> None:
    seen: list[int] = []

    def signal(history: list[Candle]) -> dict[str, object] | None:
        seen.append(len(history))
        if len(history) < 2:
            return None
        last, prev = history[-1], history[-2]
        if last.close > prev.close:
            return {"direction": TradeDirection.BUY, "volume": 0.01,
                    "stop_loss": last.close - 5.0, "take_profit": last.close + 5.0}
        return None

    engine = BacktestEngine(SimulatedBroker(), 10000, 20)
    trades = engine.run(zigzag(60), signal)
    assert len(trades) >= 1
    assert min(seen) == 21  # first call sees warmup+1 completed candles


def test_walk_forward_split() -> None:
    in_sample, out_sample = WalkForward.split(zigzag(100), 0.7)
    assert len(in_sample) == 70
    assert len(out_sample) == 30
