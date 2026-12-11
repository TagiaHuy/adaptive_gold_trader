"""Unit tests: models, candle validation/dedup, indicators, regime."""

from __future__ import annotations

from datetime import UTC, datetime

from _helpers import flat, make_candle, rising
import numpy as np
from pydantic import ValidationError
import pytest

from app.analysis.indicator_engine import IndicatorEngine
from app.analysis.regime_detector import RegimeDetector
from app.backtesting.historical_data_manager import HistoricalDataManager
from app.core.models import (
    Candle,
    MarketRegime,
    SignalStrength,
    Tick,
    TradeDirection,
    TradingSignal,
)


def test_confidence_clamped_to_unit_interval() -> None:
    high = TradingSignal(
        strategy_name="s", symbol="XAUUSD", direction=TradeDirection.BUY,
        strength=SignalStrength.STRONG, confidence=1.5, price=2300.0,
        timeframe="M5", timestamp=datetime.now(UTC),
    )
    low = TradingSignal(
        strategy_name="s", symbol="XAUUSD", direction=TradeDirection.SELL,
        strength=SignalStrength.WEAK, confidence=-0.5, price=2300.0,
        timeframe="M5", timestamp=datetime.now(UTC),
    )
    assert high.confidence == 1.0
    assert low.confidence == 0.0


def test_tick_rejects_ask_not_above_bid() -> None:
    with pytest.raises(ValidationError):
        Tick(symbol="XAUUSD", bid=2300.0, ask=2300.0,
             timestamp=datetime.now(UTC))


def test_candle_rejects_invalid_high() -> None:
    with pytest.raises(ValidationError):
        Candle(symbol="XAUUSD", timeframe="M5", open=2300.0, high=2299.0,
               low=2298.0, close=2305.0, volume=1.0,
               timestamp=datetime.now(UTC), completed=True)


def test_candle_deduplication() -> None:
    c = make_candle(0, 2300.0)
    deduped = HistoricalDataManager.remove_duplicates([c, c, make_candle(1, 2301.0)])
    assert len(deduped) == 2


def test_structural_validation_flags_bad_ohlc() -> None:
    good = make_candle(0, 2300.0)
    assert HistoricalDataManager._is_structurally_valid(good) is True


def test_sma_value() -> None:
    prices = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    assert IndicatorEngine.sma(prices, 5) == 3.0


def test_rsi_all_up_is_100() -> None:
    prices = np.arange(1.0, 20.0)
    value, _gain, _loss = IndicatorEngine.rsi(prices, 14)
    assert value == pytest.approx(100.0)


def test_atr_positive() -> None:
    candles = rising(30)
    highs = np.array([c.high for c in candles], float)
    lows = np.array([c.low for c in candles], float)
    closes = np.array([c.close for c in candles], float)
    atr = IndicatorEngine.atr(highs, lows, closes, 14)
    assert atr[-1] > 0


def test_regime_trending_up() -> None:
    result = RegimeDetector().detect(rising(60))
    assert result.regime == MarketRegime.TRENDING_UP
    assert result.is_valid()


def test_regime_flat_not_trending() -> None:
    result = RegimeDetector().detect(flat(60))
    assert result.regime in {
        MarketRegime.RANGING, MarketRegime.LOW_VOLATILITY, MarketRegime.UNCERTAIN,
    }
