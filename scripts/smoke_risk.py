# ruff: noqa: T201
"""Smoke test for Phase 6 risk management."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.models import SymbolSpecification, TradeDirection
from app.risk.circuit_breaker import CircuitBreaker
from app.risk.exposure_manager import ExposureManager
from app.risk.filters import NewsFilter, SpreadFilter
from app.risk.margin_manager import MarginManager
from app.risk.position_sizing import PositionSizer
from app.risk.risk_manager import RiskManager
from app.risk.stop_manager import StopManager

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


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

    print("PositionSizing")
    ps = PositionSizer(risk_per_trade_pct=0.25, max_risk_percent=0.25)
    res = ps.calculate(10000, 5.0, s)
    check(res.approved and abs(res.volume - 0.05) < 1e-9, "0.25% risk -> 0.05 lots")
    check(abs(res.risk_percent - 0.25) < 1e-6, "recomputed risk ~= 0.25%")
    check(not ps.calculate(10, 5.0, s).approved, "tiny equity below min volume rejected")
    check(ps.normalize_volume_down(0.037, s) == 0.03, "volume normalized down to step")

    print("StopManager")
    sm = StopManager(min_reward_risk=1.5, stop_level_points=10, point=0.01)
    check(sm.validate(TradeDirection.BUY, 2300, 2295, 2310) == [], "valid BUY stop")
    check("buy_stop_above_entry" in sm.validate(TradeDirection.BUY, 2300, 2301, 2310),
          "BUY stop above entry rejected")
    check("sell_stop_below_entry" in sm.validate(TradeDirection.SELL, 2300, 2299, 2280),
          "SELL stop below entry rejected")
    check("reward_risk_too_low" in sm.validate(TradeDirection.BUY, 2300, 2295, 2305),
          "low reward/risk rejected")
    check("missing_stop_loss" in sm.validate(TradeDirection.BUY, 2300, None, 2310),
          "missing stop rejected")

    print("Filters")
    check(not SpreadFilter(50).check(100).approved, "abnormal spread rejected")
    check(SpreadFilter(50).check(10).approved, "normal spread allowed")
    nf = NewsFilter(30, 30, "reject")
    check(not nf.check(NOW, [{"time": NOW}]).approved, "news blackout active")
    check(nf.check(NOW, []).approved, "no events -> allowed")
    check(not nf.check(NOW, None).approved, "news unavailable failsafe rejects")

    print("ExposureManager")
    em = ExposureManager(max_open_positions=2, max_aggregate_risk_pct=0.75)
    check("max_open_positions" in em.validate([{"risk_pct": 0.2}, {"risk_pct": 0.2}], 0.25),
          "max open positions enforced")
    check("max_aggregate_risk" in em.validate([{"risk_pct": 0.6}], 0.25),
          "aggregate risk enforced")
    check("duplicate_exposure" in em.validate(
        [{"risk_pct": 0.1, "direction": TradeDirection.BUY, "strategy": "T"}],
        0.2, new_direction=TradeDirection.BUY, new_strategy="T"),
        "duplicate exposure detected")

    print("MarginManager")
    mm = MarginManager(free_margin_reserve_pct=30)
    req = mm.estimate_required_margin(0.05, 100, 2300, 100)
    check(abs(req - 115.0) < 1e-6, "required margin estimate")
    check("insufficient_margin" in mm.validate(10000, 100, req), "insufficient margin rejected")
    check("free_margin_reserve_breach" in mm.validate(10000, 4000, 1500),
          "margin reserve breach detected")

    print("CircuitBreaker")
    cb = CircuitBreaker(daily_loss_limit_pct=1.0, max_drawdown_pct=5.0,
                        max_daily_trades=10, require_authorized_reset=True)
    cb.start_day(10000)
    cb.evaluate(9800)
    check(cb.tripped and cb.trip_reason == "daily_loss_limit", "daily loss trips breaker")
    check(cb.block_new_entries, "tripped breaker blocks new entries")
    check(cb.reset() is False, "unauthorized reset refused")
    check(cb.reset(authorized=True) is True and not cb.tripped, "authorized reset works")
    cb2 = CircuitBreaker(max_daily_trades=1)
    cb2.start_day(10000)
    cb2.record_trade()
    cb2.record_trade()
    check(cb2.trip_reason == "max_daily_trades", "daily trade limit enforced")

    print("RiskManager (approved)")
    rm = RiskManager.default()
    d = rm.assess(
        symbol="XAUUSD", direction=TradeDirection.BUY, entry=2300.0, stop_loss=2295.0,
        take_profit=2310.0, equity=10000.0, spec=s, spread_points=10.0,
        session="london", atr=0.5, now=NOW, news_events=[],
        existing_positions=[], free_margin=9000.0, leverage=100.0,
        strategy_name="TrendFollowingStrategy",
    )
    check(d.approved, "valid trade approved")
    check(abs(d.approved_volume - 0.05) < 1e-9, "approved volume 0.05")
    check("position_sizing" in d.checks_passed and "margin" in d.checks_passed,
          "sizing & margin checks passed")

    print("RiskManager (rejected: below min volume)")
    d2 = rm.assess(
        symbol="XAUUSD", direction=TradeDirection.BUY, entry=2300.0, stop_loss=2295.0,
        take_profit=2310.0, equity=10.0, spec=s, spread_points=10.0,
        session="london", atr=0.5, now=NOW, news_events=[],
        existing_positions=[], free_margin=10.0, leverage=100.0,
    )
    check(not d2.approved and d2.approved_volume == 0.0, "tiny equity rejected")
    check("below_min_volume" in d2.checks_failed, "rejection reason recorded")
    check(d2.rejection_reason is not None, "rejection_reason populated")

    print("RiskManager (rejected: abnormal spread)")
    d3 = rm.assess(
        symbol="XAUUSD", direction=TradeDirection.BUY, entry=2300.0, stop_loss=2295.0,
        take_profit=2310.0, equity=10000.0, spec=s, spread_points=100.0,
        session="london", atr=0.5, now=NOW, news_events=[],
        existing_positions=[], free_margin=9000.0,
    )
    check("abnormal_spread" in d3.checks_failed, "abnormal spread blocks entry")

    print("RiskManager (rejected: circuit breaker)")
    rm2 = RiskManager.default()
    rm2.circuit.start_day(10000)
    rm2.circuit.evaluate(9800)
    d4 = rm2.assess(
        symbol="XAUUSD", direction=TradeDirection.BUY, entry=2300.0, stop_loss=2295.0,
        take_profit=2310.0, equity=9800.0, spec=s, spread_points=10.0,
        session="london", atr=0.5, now=NOW, news_events=[],
        existing_positions=[], free_margin=9000.0,
    )
    check(not d4.approved and any("circuit_breaker" in r for r in d4.checks_failed),
          "circuit breaker blocks new entries")

    print("\nALL RISK SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
