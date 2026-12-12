"""ScalpingStrategy - Fast short-term scalping strategy for M1/M5 timeframes.

A dedicated scalping strategy that:
- Uses a fast EMA crossover (5/13) for short-term direction
- Uses RSI momentum alignment as confirmation
- Uses ATR for dynamic, tight stop-loss / take-profit placement
- Returns explicit stop-loss and take-profit prices (not None), so the bot
  enters scalps with volatility-scaled risk instead of fixed-point stops
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from app.analysis.indicator_engine import IndicatorEngine
from app.core.models import Candle, MarketRegime, SignalStrength, TradeDirection
from app.strategies.strategy_base import BaseStrategy


class ScalpingStrategy(BaseStrategy):
    """Fast EMA crossover scalping with ATR-based stops and take-profits."""

    FAST_EMA_PERIOD = 5
    SLOW_EMA_PERIOD = 13
    RSI_PERIOD = 14
    RSI_MID = 50.0
    ATR_PERIOD = 14
    ATR_STOP_MULTIPLE = 1.2  # tight stop beyond entry
    ATR_TP_MULTIPLE = 2.4    # ~2:1 reward-to-risk
    MIN_RR = 1.5             # minimum reward:risk to accept a scalp

    def __init__(self, config: Optional[dict[str, Any]] = None) -> None:
        super().__init__(config)
        if config:
            self.FAST_EMA_PERIOD = int(config.get("fast_ema_period", self.FAST_EMA_PERIOD))
            self.SLOW_EMA_PERIOD = int(config.get("slow_ema_period", self.SLOW_EMA_PERIOD))
            self.RSI_PERIOD = int(config.get("rsi_period", self.RSI_PERIOD))
            self.ATR_PERIOD = int(config.get("atr_period", self.ATR_PERIOD))
            self.ATR_STOP_MULTIPLE = float(config.get("atr_stop_multiple", self.ATR_STOP_MULTIPLE))
            self.ATR_TP_MULTIPLE = float(config.get("atr_tp_multiple", self.ATR_TP_MULTIPLE))
            self.MIN_RR = float(config.get("min_rr", self.MIN_RR))

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Scalping needs movement: trending, breakout or high volatility."""
        return regime in (
            MarketRegime.TRENDING_UP,
            MarketRegime.TRENDING_DOWN,
            MarketRegime.BREAKOUT,
            MarketRegime.HIGH_VOLATILITY,
        )

    def apply_timeframe(self, timeframe: str) -> bool:
        """Scalping is only defined for fast timeframes."""
        return timeframe in ("M1", "M5")

    @staticmethod
    def _series(candles_by_timeframe: dict[str, list[Candle]]) -> list[Candle]:
        return candles_by_timeframe.get("M1") or candles_by_timeframe.get("M5") or []

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> Optional[dict]:
        """Generate a scalping signal with explicit ATR-based SL/TP."""
        series = self._series(candles_by_timeframe)
        min_len = max(self.FAST_EMA_PERIOD, self.SLOW_EMA_PERIOD,
                      self.RSI_PERIOD, self.ATR_PERIOD) + 2
        if len(series) < min_len:
            return None

        closes = np.array([c.close for c in series], dtype=float)
        highs = np.array([c.high for c in series], dtype=float)
        lows = np.array([c.low for c in series], dtype=float)

        atr_values = IndicatorEngine.atr(highs, lows, closes, self.ATR_PERIOD)
        atr = float(atr_values[-1]) if np.isfinite(atr_values[-1]) else 0.0
        if atr <= 0:
            return None

        fast = IndicatorEngine.ema_array(closes, self.FAST_EMA_PERIOD)
        slow = IndicatorEngine.ema_array(closes, self.SLOW_EMA_PERIOD)
        fast_now, slow_now = float(fast[-1]), float(slow[-1])
        fast_prev, slow_prev = float(fast[-2]), float(slow[-2])

        rsi, _, _ = IndicatorEngine.rsi(closes, self.RSI_PERIOD)
        rsi = float(rsi)

        price = float(candle.close)

        direction: TradeDirection | None = None
        if fast_now > slow_now and fast_prev <= slow_prev and rsi > self.RSI_MID:
            direction = TradeDirection.BUY
        elif fast_now < slow_now and fast_prev >= slow_prev and rsi < self.RSI_MID:
            direction = TradeDirection.SELL

        if direction is None:
            return None

        stop_distance = atr * self.ATR_STOP_MULTIPLE
        tp_distance = atr * self.ATR_TP_MULTIPLE

        if direction == TradeDirection.BUY:
            stop_loss = price - stop_distance
            take_profit = price + tp_distance
        else:
            stop_loss = price + stop_distance
            take_profit = price - tp_distance

        reward_risk = (tp_distance / stop_distance) if stop_distance > 0 else 0.0
        if reward_risk < self.MIN_RR:
            return None

        ema_gap = abs(fast_now - slow_now)
        ema_factor = min(1.0, ema_gap / (atr + 1e-9))
        rsi_factor = min(1.0, abs(rsi - self.RSI_MID) / 50.0)
        confidence = min(1.0, 0.4 + 0.35 * ema_factor + 0.25 * rsi_factor)

        strength = (
            SignalStrength.STRONG if confidence > 0.7
            else SignalStrength.MODERATE if confidence > 0.5
            else SignalStrength.WEAK
        )

        return {
            "direction": direction,
            "price": price,
            "stop_loss": round(stop_loss, 5),
            "take_profit": round(take_profit, 5),
            "confidence": round(confidence, 4),
            "strength": strength,
            "regime": "scalping",
            "metadata": {
                "fast_ema": round(fast_now, 5),
                "slow_ema": round(slow_now, 5),
                "rsi": round(rsi, 2),
                "atr": round(atr, 5),
                "stop_distance": round(stop_distance, 5),
                "reward_risk": round(reward_risk, 2),
            },
        }

    def calculate_stop_loss(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Fallback stop-loss (not used by the engine, which reads the signal)."""
        atr = data_provider.get_spread_price_units() if data_provider else 0.01
        distance = atr * self.ATR_STOP_MULTIPLE
        return (candle.low - distance) if direction == TradeDirection.BUY else (candle.high + distance)

    def calculate_take_profit(
        self,
        candle: Candle,
        direction: TradeDirection,
        data_provider: Any,
    ) -> Optional[float]:
        """Fallback take-profit (not used by the engine)."""
        atr = data_provider.get_spread_price_units() if data_provider else 0.01
        distance = atr * self.ATR_TP_MULTIPLE
        return (candle.close + distance) if direction == TradeDirection.BUY else (candle.close - distance)

    def get_strategy_metadata(self) -> dict[str, Any]:
        """Return strategy metadata."""
        metadata = super().get_strategy_metadata()
        metadata.update(
            {
                "fast_ema_period": self.FAST_EMA_PERIOD,
                "slow_ema_period": self.SLOW_EMA_PERIOD,
                "rsi_period": self.RSI_PERIOD,
                "atr_period": self.ATR_PERIOD,
                "atr_stop_multiple": self.ATR_STOP_MULTIPLE,
                "atr_tp_multiple": self.ATR_TP_MULTIPLE,
                "min_rr": self.MIN_RR,
                "strategy_type": "scalping",
            }
        )
        return metadata