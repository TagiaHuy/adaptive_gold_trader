# ruff: noqa: T201
"""Smoke test for Phase 8 backtesting."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.backtesting.backtest_engine import BacktestEngine
from app.backtesting.historical_data_manager import HistoricalDataManager
from app.backtesting.performance_analyzer import PerformanceAnalyzer
from app.backtesting.simulated_broker import SimulatedBroker
from app.backtesting.walk_forward import WalkForward
from app.core.models import Candle, TradeDirection


def make_candle(i: int, close: float, tf: str = "M5") -> Candle:
    o = close - 0.3
    h = max(o, close) + 0.5
    lo = min(o, close) - 0.5
    return Candle(
        symbol="XAUUSD", timeframe=tf, open=round(o, 2), high=round(h, 2),
        low=round(lo, 2), close=round(close, 2), volume=100.0,
        timestamp=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * i),
        completed=True,
    )


def zigzag(n: int = 90) -> list[Candle]:
    out = []
    for i in range(n):
        base = 2300.0 + i * 0.8 + (2.0 if i % 4 < 2 else -2.0)
        out.append(make_candle(i, base))
    return out


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print(f"  OK  {msg}")


def main() -> None:
    print("HistoricalDataManager")
    hdm = HistoricalDataManager()
    candles = zigzag(40)
    with_dup = [*candles, candles[5]]
    ds = hdm.ingest(with_dup, "XAUUSD", "M5", source="mock")
    check(ds.version == 1, "version starts at 1")
    check(len(ds.candles) == 40, "duplicates removed")
    check(ds.provenance["input_count"] == "41", "provenance records input count")
    ds2 = hdm.ingest(candles, "XAUUSD", "M5", source="mock")
    check(ds2.version == 2, "version increments on re-ingest")
    try:
        hdm.ingest([make_candle(0, 2300.0, tf="H1")], "XAUUSD", "M5")
        raise AssertionError("expected error")  # noqa: TRY003
    except ValueError:
        print("  OK  timeframe mismatch rejected")

    print("SimulatedBroker")
    br = SimulatedBroker(spread=0.2, commission_per_lot=1.0)
    pos, reason = br.open_market(TradeDirection.BUY, 0.01, 2300.0,
                                 candles[0].timestamp, balance=10000)
    check(pos is not None and reason is None, "BUY position opened")
    assert pos is not None
    check(pos.entry_price == 2300.1, "entry includes half-spread")
    pos.stop_loss, pos.take_profit = 2295.0, 2310.0
    tp_candle = make_candle(1, 2305.0)
    tp_candle_hi = Candle(**{**tp_candle.model_dump(), "high": 2311.0})
    tp_trade = br.check_exit(pos, tp_candle_hi)
    check(tp_trade is not None and tp_trade.reason == "tp" and tp_trade.pnl > 0,
          "take-profit exit yields profit")
    pos2, _ = br.open_market(TradeDirection.SELL, 0.01, 2300.0,
                             candles[0].timestamp, balance=10000)
    assert pos2 is not None
    pos2.stop_loss, pos2.take_profit = 2305.0, 2290.0
    sl_candle = make_candle(2, 2304.0)
    sl_candle_hi = Candle(**{**sl_candle.model_dump(), "high": 2306.0})
    sl_trade = br.check_exit(pos2, sl_candle_hi)
    check(sl_trade is not None and sl_trade.reason == "sl" and sl_trade.pnl < 0,
          "stop-loss exit yields loss")
    none_pos, why = br.open_market(TradeDirection.BUY, 1.0, 2300.0,
                                   candles[0].timestamp, balance=5.0)
    check(none_pos is None and why == "insufficient_margin", "margin restriction enforced")
    bad_pos, why2 = br.open_market(TradeDirection.BUY, 0.015, 2300.0,
                                   candles[0].timestamp, balance=10000)
    check(bad_pos is None and why2 == "volume_step_misaligned", "misaligned volume rejected")

    print("PerformanceAnalyzer")
    t0 = candles[0].timestamp
    sample = [
        {"pnl": 5.0, "open_time": t0, "close_time": t0 + timedelta(hours=1),
         "regime": "trending_up", "session": "london"},
        {"pnl": -3.0, "open_time": t0, "close_time": t0 + timedelta(hours=1),
         "regime": "trending_up", "session": "london"},
        {"pnl": 2.0, "open_time": t0, "close_time": t0 + timedelta(hours=1),
         "regime": "ranging", "session": "new_york"},
    ]
    prof = PerformanceAnalyzer.analyze(sample)
    check(prof["num_trades"] == 3 and abs(prof["net_profit"] - 4.0) < 1e-9,
          "net profit computed")
    check(abs(prof["win_rate"] - round(2 / 3, 4)) < 1e-9, "win rate computed")
    check(PerformanceAnalyzer.under_spread(sample, 1.0)["net_profit"] < prof["net_profit"],
          "spread cost reduces net profit")
    check(PerformanceAnalyzer.by_regime(sample, "trending_up")["num_trades"] == 2,
          "performance by regime")
    check(PerformanceAnalyzer.by_session(sample, "new_york")["num_trades"] == 1,
          "performance by session")

    print("BacktestEngine")
    seen: list[int] = []

    def signal(history: list[Candle]) -> dict[str, object] | None:
        seen.append(len(history))
        if len(history) < 2:
            return None
        last, prev = history[-1], history[-2]
        if last.close > prev.close:
            return {"direction": TradeDirection.BUY, "volume": 0.01,
                    "stop_loss": last.close - 5.0, "take_profit": last.close + 5.0,
                    "regime": "trending_up", "session": "london", "strategy": "demo"}
        return None

    data = zigzag(90)
    bt = BacktestEngine(SimulatedBroker(spread=0.2, commission_per_lot=1.0), 10000, 30)
    bt_trades = bt.run(data, signal)
    check(len(bt_trades) >= 1, "backtest produced trades")
    check(min(seen) == 31, "signal receives only completed history (no lookahead)")
    check(all(seen[i] <= seen[i + 1] for i in range(len(seen) - 1)),
          "history grows monotonically")
    bt2 = BacktestEngine(SimulatedBroker(spread=0.2, commission_per_lot=1.0), 10000, 30)
    bt2_trades = bt2.run(data, signal)
    check([t["pnl"] for t in bt_trades] == [t["pnl"] for t in bt2_trades],
          "backtest is reproducible")

    print("WalkForward")
    wf = WalkForward(starting_balance=10000, warmup=10)
    is_c, oos_c = wf.split(zigzag(100), 0.7)
    check(len(is_c) == 70 and len(oos_c) == 30, "in/out split sizes")
    wf_res = wf.run(zigzag(100), signal, in_ratio=0.7)
    check("in_sample" in wf_res and "out_sample" in wf_res,
          "in-sample and out-of-sample metrics present")
    sens = wf.parameter_sensitivity(zigzag(100), lambda _tp: signal, [1.0, 2.0, 3.0])
    check(set(sens) == {"1.0", "2.0", "3.0"}, "parameter sensitivity grid")
    cmp = WalkForward.compare(wf_res["in_sample"], wf_res["out_sample"])
    check("net_profit_diff" in cmp and "win_rate_diff" in cmp, "adaptive vs individual comparison")
    windows_res = wf.run_windows(zigzag(120), signal, windows=3, in_ratio=0.7)
    check(len(windows_res["windows"]) == 3, "walk-forward windows produced")
    check("aggregate_out_of_sample" in windows_res, "aggregate OOS metrics present")

    print("\nALL BACKTEST SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
