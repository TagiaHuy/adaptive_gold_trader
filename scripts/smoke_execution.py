# ruff: noqa: T201
"""Smoke test for Phase 7 execution."""

from __future__ import annotations

from app.core.models import SymbolSpecification, TradeDirection
from app.execution.execution_engine import ExecutionEngine
from app.execution.order_builder import OrderBuilder, OrderValidationError
from app.execution.paper_executor import PaperExecutor
from app.execution.position_manager import PositionManager
from app.execution.trade_reconciler import TradeReconciler


def spec() -> SymbolSpecification:
    return SymbolSpecification(
        symbol="XAUUSD", base_symbol="XAUUSD", digits=2, point=0.01,
        tick_size=0.01, tick_value=1.0, contract_size=100.0, volume_min=0.01,
        volume_max=100.0, volume_step=0.01, stop_level=10.0, freeze_level=0.0,
        trade_mode="full", currency_base="XAU", currency_profit="USD",
        currency_margin="USD",
    )


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)
    print(f"  OK  {msg}")


def main() -> None:
    s = spec()
    builder = OrderBuilder("XAUUSD", deviation_points=10)

    print("OrderBuilder")
    order = builder.build(TradeDirection.BUY, 0.05, s, price=2300.0,
                          stop_loss=2295.0, take_profit=2310.0,
                          strategy="TrendFollowingStrategy")
    check(len(order.internal_id) == 32, "unique internal id generated")
    check(builder.validate(TradeDirection.BUY, 0.037, s) == ["volume_step_misaligned"],
          "misaligned volume rejected")
    check("volume_below_min" in builder.validate(TradeDirection.BUY, 0.001, s),
          "below-min volume rejected")
    check("volume_above_max" in builder.validate(TradeDirection.BUY, 500.0, s),
          "above-max volume rejected")
    try:
        builder.build(TradeDirection.BUY, 0.037, s)
        raise AssertionError("expected error")  # noqa: TRY003
    except OrderValidationError:
        print("  OK  build raises OrderValidationError on bad volume")

    print("PaperExecutor")
    pe = PaperExecutor(slippage_price=0.1)
    res = pe.submit(order, market_bid=2299.8, market_ask=2300.0)
    check(res.is_filled, "BUY order filled")
    check(abs(res.avg_price - 2300.1) < 1e-9, "BUY fills at ask + slippage")
    sell = builder.build(TradeDirection.SELL, 0.05, s, price=2300.0, stop_loss=2305.0)
    sres = pe.submit(sell, market_bid=2299.8, market_ask=2300.0)
    check(abs(sres.avg_price - 2299.7) < 1e-9, "SELL fills at bid - slippage")
    partial_pe = PaperExecutor(allow_partial=True, fill_ratio=0.5)
    pres = partial_pe.submit(order, market_bid=2299.8, market_ask=2300.0)
    check(pres.status.value == "partially_filled" and abs(pres.filled_volume - 0.025) < 1e-9,
          "partial fill simulated")
    bad = pe.submit(order, market_bid=2300.0, market_ask=2300.0)
    check(bad.is_rejected and bad.reason == "invalid_market", "invalid market rejected")

    print("ExecutionEngine")
    engine = ExecutionEngine(pe, mode="demo")
    check(engine.execute(order, risk_approved=False, system_ready=True,
                         market_bid=2299.8, market_ask=2300.0).reason == "risk_not_approved",
          "risk approval enforced")
    check(engine.execute(order, risk_approved=True, system_ready=False,
                         market_bid=2299.8, market_ask=2300.0).reason == "system_not_ready",
          "system readiness enforced")
    ok = engine.execute(order, risk_approved=True, system_ready=True,
                        market_bid=2299.8, market_ask=2300.0)
    check(ok.is_filled, "approved order executed")
    dup = engine.execute(order, risk_approved=True, system_ready=True,
                         market_bid=2299.8, market_ask=2300.0)
    check(dup.reason == "duplicate_order", "duplicate order prevented")
    live = ExecutionEngine(pe, mode="live")
    check(live.execute(order, risk_approved=True, system_ready=True,
                       market_bid=2299.8, market_ask=2300.0).reason == "mode_not_allowed",
          "live mode blocked (DEMO-only)")

    print("PositionManager")
    pm = PositionManager()
    pos = pm.open_from_result(order, ok)
    check(pos is not None and len(pm.get_open_positions()) == 1, "position recorded")
    assert pos is not None
    check(pm.modify_stop_loss(pos.ticket, 2290.0), "stop loss modified")
    snap_bad = {pos.ticket: {"volume": pos.volume, "stop_loss": 1.0,
                             "take_profit": pos.take_profit}}
    check(pos.ticket in pm.detect_external_modifications(snap_bad),
          "external modification detected")
    reduced = pm.partial_close(pos.ticket, 0.02)
    check(reduced is not None and abs(reduced.volume - 0.03) < 1e-9,
          "partial close reduces volume")
    check(pm.close_position(pos.ticket) is not None and pm.get_open_positions() == [],
          "position closed")

    print("TradeReconciler")
    rec = TradeReconciler()
    pm2 = PositionManager()
    p2pos = pm2.open_from_result(order, ok)
    assert p2pos is not None
    broker_ok = [{"ticket": p2pos.ticket, "volume": p2pos.volume,
                  "stop_loss": p2pos.stop_loss, "take_profit": p2pos.take_profit}]
    r = rec.reconcile(pm2.get_open_positions(), broker_ok)
    check(rec.is_resolved and r["missing_internal_records"] == [], "matching states resolved")
    r2 = rec.reconcile(pm2.get_open_positions(),
                       [*broker_ok, {"ticket": "unknown", "volume": 0.01}])
    check("unknown" in r2["missing_internal_records"] and not rec.is_resolved,
          "missing internal record detected")
    r3 = rec.reconcile(pm2.get_open_positions(), [])
    check(p2pos.ticket in r3["orphaned_broker_positions"], "orphaned broker position detected")
    r4 = rec.reconcile(pm2.get_open_positions(),
                       [{"ticket": p2pos.ticket, "volume": 9.99,
                         "stop_loss": p2pos.stop_loss, "take_profit": p2pos.take_profit}])
    check(p2pos.ticket in r4["mismatched"], "mismatched volume detected")

    print("\nALL EXECUTION SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
