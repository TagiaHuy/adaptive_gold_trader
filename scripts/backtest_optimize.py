"""Grid-search the adaptive risk parameters offline and rank the results.

Usage:
    python scripts/backtest_optimize.py

Generates synthetic OHLCV (or reads CSV data/backtest.csv) and replays an
EMA-cross signal through the adaptive framework across a grid of
risk-per-trade, reward:risk ratio and volatility multipliers, then reports
profit factor, max drawdown, win rate, expectancy and risk-adjusted return,
both overall and per volatility regime (low / normal / high).
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta
from itertools import product

from app.backtesting.performance_analyzer import PerformanceAnalyzer
from app.core.models import Candle, SymbolSpecification, TradeDirection
from app.risk.backtest import run_adaptive_backtest


def make_candles(n: int = 800, seed: int = 7) -> list[Candle]:
    rng = random.Random(seed)
    price = 2000.0
    candles: list[Candle] = []
    t0 = datetime(2024, 1, 1, tzinfo=UTC)
    for i in range(n):
        # Alternate calm / volatile phases to exercise the regime classifier.
        vol = 1.0 if (i % 200) < 100 else 3.5
        drift = 0.08 if (i % 200) < 100 else -0.06
        o = price
        c = price + drift + rng.gauss(0, vol)
        h = max(o, c) + abs(rng.gauss(0, vol))
        l = min(o, c) - abs(rng.gauss(0, vol))
        candles.append(Candle(
            symbol="XAUUSD", timeframe="H1", open=round(o, 2), high=round(h, 2),
            low=round(l, 2), close=round(c, 2), volume=100.0,
            timestamp=t0 + timedelta(hours=i), completed=True,
        ))
        price = c
    return candles


def ema(values: list[float], period: int) -> float:
    k = 2.0 / (period + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def ema_cross_signal(history: list[Candle]) -> dict | None:
    closes = [c.close for c in history]
    if len(closes) < 40:
        return None
    fast = ema(closes, 9)
    slow = ema(closes, 26)
    prev_fast = ema(closes[:-1], 9)
    prev_slow = ema(closes[:-1], 26)
    direction = None
    if prev_fast <= prev_slow and fast > slow:
        direction = TradeDirection.BUY
    elif prev_fast >= prev_slow and fast < slow:
        direction = TradeDirection.SELL
    if direction is None:
        return None
    return {"direction": direction}


def spec() -> SymbolSpecification:
    return SymbolSpecification(
        symbol="XAUUSD", base_symbol="XAUUSD", digits=2, point=0.01, tick_size=0.01,
        tick_value=1.0, contract_size=100.0, volume_min=0.01, volume_max=100.0,
        volume_step=0.01, stop_level=0.0, freeze_level=0.0, trade_mode="full",
        currency_base="XAU", currency_profit="USD", currency_margin="USD",
    )


def score_for(metrics: dict) -> float:
    """Primary ranking key: risk-adjusted return (mean/std unless degenerate)."""
    if metrics["num_trades"] == 0:
        return float("-inf")
    return metrics["sharpe_ratio"]


def main() -> None:
    candles = make_candles()
    grid = list(product(
        [0.1, 0.25, 0.5],          # risk_per_trade_pct
        [1.5, 2.0, 3.0],           # reward_risk_ratio
        [1.2, 1.35, 1.6],          # high_vol_mult
    ))
    print(f"grid size = {len(grid)} over {len(candles)} candles")

    rows = []
    for risk_pct, rr, hv in grid:
        params = {
            "risk_per_trade_pct": risk_pct,
            "reward_risk_ratio": rr,
            "low_vol_mult": 0.75,
            "high_vol_mult": hv,
            "slippage_points": 1.0,
            "commission_per_lot": 7.0,
        }
        trades = run_adaptive_backtest(
            candles, ema_cross_signal, spec(), 10000.0, params,
            broker_kwargs={"spread": 0.2, "slippage": 0.1, "commission_per_lot": 7.0,
                           "contract_size": 100.0},
        )
        overall = PerformanceAnalyzer.analyze(trades)
        rows.append((params, trades, overall))

    rows.sort(key=lambda r: score_for(r[2]), reverse=True)
    print("\nTop 8 (ranked by risk-adjusted return):")
    print(f"{'risk%':>6} {'R:R':>4} {'hiVol':>5} {'trades':>6} {'PF':>7} {'win%':>6} "
          f"{'exp':>7} {'maxDD%':>7} {'sharpe':>8} {'net':>9}")
    for params, trades, m in rows[:8]:
        pf = m["profit_factor"]
        pf_s = "inf" if pf == float("inf") else f"{pf:.2f}"
        print(f"{params['risk_per_trade_pct']:>6} {params['reward_risk_ratio']:>4} "
              f"{params['high_vol_mult']:>5} {m['num_trades']:>6} {pf_s:>7} "
              f"{m['win_rate']*100:>6.0f} {m['expectancy']:>7.2f} "
              f"{m['max_drawdown_pct']:>7.2f} {m['sharpe_ratio']:>8.2f} "
              f"{m['net_profit']:>9.2f}")

    best = rows[0]
    print("\nBest combo per volatility regime:")
    for regime in ("low", "normal", "high"):
        prints = PerformanceAnalyzer.by_regime(best[1], regime)
        if not prints or prints["num_trades"] == 0:
            print(f"  {regime:>6}: (no trades)")
            continue
        print(f"  {regime:>6}: trades={prints['num_trades']} win%={prints['win_rate']*100:.0f} "
              f"PF={prints['profit_factor'] if prints['profit_factor']!=float('inf') else 'inf'} "
              f"exp={prints['expectancy']:.2f}")


if __name__ == "__main__":
    main()