# ruff: noqa: T201
"""Smoke test for Phase 3 analyzers and Phase 5 StrategyManager wiring."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.adaptive.strategy_manager import StrategyManager
from app.analysis.market_structure_analyzer import MarketStructureAnalyzer
from app.analysis.regime_detector import RegimeDetector, RegimeResult
from app.analysis.trend_analyzer import TrendAnalyzer, TrendDirection
from app.analysis.volatility_analyzer import VolatilityAnalyzer
from app.core.models import Candle, MarketRegime


def make_candle(idx: int, o: float, h: float, low: float, c: float) -> Candle:
    return Candle(
        symbol="XAUUSD",
        timeframe="M5",
        open=round(o, 2),
        high=round(h, 2),
        low=round(low, 2),
        close=round(c, 2),
        volume=100.0,
        timestamp=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * idx),
        completed=True,
    )


def uptrend_candles(n: int = 60) -> list[Candle]:
    candles = []
    price = 2300.0
    for i in range(n):
        step = 0.5 + (i % 3) * 0.05
        o = price
        c = price + step
        h = max(o, c) + 0.2
        lo = min(o, c) - 0.2
        candles.append(make_candle(i, o, h, lo, c))
        price = c
    return candles


def flat_candles(n: int = 60) -> list[Candle]:
    candles = []
    for i in range(n):
        base = 2300.0 + (0.2 if i % 2 == 0 else -0.2)
        o = base
        c = base + (0.05 if i % 2 == 0 else -0.05)
        h = max(o, c) + 0.05
        lo = min(o, c) - 0.05
        candles.append(make_candle(i, o, h, lo, c))
    return candles


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print(f"  OK  {msg}")


def main() -> None:
    print("TrendAnalyzer")
    ta = TrendAnalyzer()
    up = uptrend_candles()
    flat = flat_candles()
    check(ta.detect_trend(up) == TrendDirection.UP, "detects UP trend on rising series")
    bias = ta.get_directional_bias(up)
    check(bias is not None and bias.value == "buy", "directional bias is BUY on uptrend")
    check(
        ta.multi_timeframe_alignment(
            {"M5": TrendDirection.UP, "H1": TrendDirection.UP}
        ),
        "multi-timeframe alignment true when both UP",
    )

    print("VolatilityAnalyzer")
    va = VolatilityAnalyzer()
    atr = va.atr_volatility(up)
    baseline = va.historical_atr_baseline(up)
    check(atr > 0, "ATR volatility computed > 0")
    check(baseline > 0, "historical ATR baseline > 0")
    check(va.dynamic_stop_distance(atr) > 0, "dynamic stop distance > 0")

    print("MarketStructureAnalyzer")
    ms = MarketStructureAnalyzer()
    ctx = ms.get_market_structure_context(up)
    check(
        set(ctx.keys())
        == {
            "swing_highs",
            "swing_lows",
            "resistance",
            "support",
            "structure_break",
        },
        "structure context has expected keys",
    )

    print("RegimeDetector")
    rd = RegimeDetector()
    res: RegimeResult = rd.detect(up)
    check(res.is_valid(), "uptrend regime result is valid (tz-aware, bounded)")
    check(res.regime == MarketRegime.TRENDING_UP, "uptrend classified as TRENDING_UP")
    check(rd.validate_regime_timestamp(res, up), "regime timestamp matches last candle")

    flat_res = rd.detect(flat)
    check(
        flat_res.regime
        in (MarketRegime.RANGING, MarketRegime.LOW_VOLATILITY, MarketRegime.UNCERTAIN),
        f"flat series is non-trending (got {flat_res.regime.value})",
    )

    print("StrategyManager (Phase 5 wiring)")
    sm = StrategyManager()
    state = sm.update(MarketRegime.TRENDING_UP, "intraday", [])
    weights = state["weights"]
    check(len(weights) == 4, "four strategy weights produced")
    check(
        all(0.10 <= w <= 0.60 + 1e-9 for w in weights.values()),
        "all weights within [0.10, 0.60]",
    )
    check(abs(sum(weights.values()) - 1.0) < 1e-6, "weights normalized to sum 1.0")
    check(len(state["selected_strategies"]) > 0, "at least one strategy selected")

    sm.record_switch()
    check(
        sm.get_adaptive_state()["switch_cooldown_remaining"] > 0,
        "switch cooldown active after record_switch",
    )

    print("StrategyManager (with trade history)")
    trades = [
        {
            "pnl": (5.0 if i % 3 else -4.0),
            "regime": "trending_up",
            "session": "london",
            "direction": "buy",
        }
        for i in range(30)
    ]
    sm2 = StrategyManager()
    state2 = sm2.update(MarketRegime.TRENDING_UP, "swing", trades)
    check(len(state2["weights"]) == 4, "weights produced with trade history")
    check(
        all(0.10 <= w <= 0.60 + 1e-9 for w in state2["weights"].values()),
        "weights bounded with trade history",
    )
    check(
        abs(sum(state2["weights"].values()) - 1.0) < 1e-6,
        "weights normalized with trade history",
    )
    check(
        sm2.get_performance_summary()["total_trades"] == 30,
        "performance summary reflects 30 trades",
    )

    print("\nALL SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
