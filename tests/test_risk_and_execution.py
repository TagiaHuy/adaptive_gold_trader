"""Unit tests: risk management and execution."""

from __future__ import annotations

from _helpers import spec
import pytest

from app.core.models import TradeDirection
from app.execution.execution_engine import ExecutionEngine
from app.execution.order_builder import OrderBuilder, OrderValidationError
from app.execution.paper_executor import PaperExecutor
from app.risk.circuit_breaker import CircuitBreaker
from app.risk.exposure_manager import ExposureManager
from app.risk.filters import SessionFilter, SpreadFilter
from app.risk.margin_manager import MarginManager
from app.risk.position_sizing import PositionSizer
from app.risk.stop_manager import StopManager


def test_position_sizing() -> None:
    res = PositionSizer(0.25, 0.25).calculate(10000, 5.0, spec())
    assert res.approved
    assert res.volume == pytest.approx(0.05)
    assert res.risk_percent == pytest.approx(0.25, abs=1e-6)


def test_volume_step_rounding() -> None:
    assert PositionSizer.normalize_volume_down(0.037, spec()) == pytest.approx(0.03)


def test_stop_loss_validation() -> None:
    sm = StopManager(min_reward_risk=1.5, stop_level_points=10, point=0.01)
    assert sm.validate(TradeDirection.BUY, 2300, 2295, 2310) == []
    assert "buy_stop_above_entry" in sm.validate(TradeDirection.BUY, 2300, 2301, 2310)
    assert "reward_risk_too_low" in sm.validate(TradeDirection.BUY, 2300, 2295, 2305)


def test_spread_and_session_filters() -> None:
    assert not SpreadFilter(50).check(100).approved
    assert SpreadFilter(50).check(10).approved
    assert not SessionFilter({"london"}).check("new_york").approved


def test_margin_checks() -> None:
    mm = MarginManager(free_margin_reserve_pct=30)
    req = mm.estimate_required_margin(0.05, 100, 2300, 100)
    assert req == pytest.approx(115.0)
    assert "insufficient_margin" in mm.validate(10000, 100, req)
    assert "free_margin_reserve_breach" in mm.validate(10000, 4000, 1500)


def test_exposure_checks() -> None:
    em = ExposureManager(max_open_positions=2, max_aggregate_risk_pct=0.75)
    assert "max_open_positions" in em.validate([{"risk_pct": 0.2}, {"risk_pct": 0.2}], 0.25)
    assert "max_aggregate_risk" in em.validate([{"risk_pct": 0.6}], 0.25)
    assert "duplicate_exposure" in em.validate(
        [{"risk_pct": 0.1, "direction": TradeDirection.BUY, "strategy": "T"}],
        0.2, new_direction=TradeDirection.BUY, new_strategy="T",
    )


def test_circuit_breaker_activation() -> None:
    cb = CircuitBreaker(daily_loss_limit_pct=1.0, require_authorized_reset=True)
    cb.start_day(10000)
    cb.evaluate(9800)
    assert cb.tripped and cb.trip_reason == "daily_loss_limit"
    assert cb.reset() is False
    assert cb.reset(authorized=True) is True


def test_order_builder_rejects_misaligned_volume() -> None:
    with pytest.raises(OrderValidationError):
        OrderBuilder("XAUUSD").build(TradeDirection.BUY, 0.037, spec())


def test_paper_executor_fill() -> None:
    order = OrderBuilder("XAUUSD").build(TradeDirection.BUY, 0.05, spec())
    result = PaperExecutor(slippage_price=0.1).submit(order, 2299.8, 2300.0)
    assert result.is_filled
    assert result.avg_price == pytest.approx(2300.1)


def test_execution_engine_prevents_duplicates() -> None:
    order = OrderBuilder("XAUUSD").build(TradeDirection.BUY, 0.05, spec())
    engine = ExecutionEngine(PaperExecutor(), mode="demo")
    assert engine.execute(order, risk_approved=True, system_ready=True,
                          market_bid=2299.8, market_ask=2300.0).is_filled
    assert engine.execute(order, risk_approved=True, system_ready=True,
                          market_bid=2299.8, market_ask=2300.0).reason == "duplicate_order"
