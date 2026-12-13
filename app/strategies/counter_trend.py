"""CounterTrendStrategy - fade overextended moves in non-trending markets.

Mean-reversion entries gated by a hard trend veto:
  * stretch    - price z-score beyond the EMA AND touching the outer Bollinger
                 band, with RSI in the oversold / overbought zone
  * trend veto - ADX must be low (not trending) so we never fade a strong trend
  * confirm    - a reversal candle (rejection) confirms the snap-back
The engine's AdaptiveStopPlanner then places a tight, structure-based stop and
a target toward the mean, and this strategy only runs when the bot's
``strategy_mode`` is ``counter``.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from app.core.models import Candle, MarketRegime, SignalStrength, TradeDirection
from app.strategies.strategy_base import BaseStrategy
from app.analysis.indicator_engine import IndicatorEngine


class CounterTrendStrategy(BaseStrategy):
    """Buy oversold / sell overbought snap-backs in ranging, low-vol regimes."""

    EMA_PERIOD = 20
    Z_SCORE_PERIOD = 20
    Z_SCORE_THRESHOLD = 2.0
    RSI_PERIOD = 14
    RSI_OVERSOLD = 30.0
    RSI_OVERBOUGHT = 70.0
    BB_PERIOD = 20
    BB_STD_DEV = 2.0
    ADX_PERIOD = 14
    ADX_VETO = 20.0

    def __init__(self, config: Optional[dict[str, Any]] = None) -> None:
        super().__init__(config)
        if config:
            self.Z_SCORE_THRESHOLD = float(config.get("z_score_threshold", self.Z_SCORE_THRESHOLD))
            self.RSI_OVERSOLD = float(config.get("rsi_oversold", self.RSI_OVERSOLD))
            self.RSI_OVERBOUGHT = float(config.get("rsi_overbought", self.RSI_OVERBOUGHT))
            self.ADX_VETO = float(config.get("adx_veto", self.ADX_VETO))

    def apply_regime(self, regime: MarketRegime) -> bool:
        """Only fade in mean-reverting conditions."""
        return regime in (MarketRegime.RANGING, MarketRegime.LOW_VOLATILITY)

    def apply_timeframe(self, timeframe: str) -> bool:
        return True

    def generate_signal(
        self,
        candle: Candle,
        candles_by_timeframe: dict[str, list[Candle]],
        data_provider: Any,
    ) -> Optional[dict[str, Any]]:
        m1 = candles_by_timeframe.get("M1", [])
        need = max(self.EMA_PERIOD, self.Z_SCORE_PERIOD, self.BB_PERIOD, self.ADX_PERIOD) + 4
        if len(m1) < need:
            return None

        closes = np.array([c.close for c in m1], dtype=float)
        highs = np.array([c.high for c in m1], dtype=float)
        lows = np.array([c.low for c in m1], dtype=float)
        opens = np.array([c.open for c in m1], dtype=float)

        rsi_val, _, _ = IndicatorEngine.rsi(closes, self.RSI_PERIOD)
        ema = IndicatorEngine.ema_array(closes, self.EMA_PERIOD)
        if len(ema) == 0:
            return None
        std = float(np.std(closes[-self.Z_SCORE_PERIOD:])) or 1e-12
        adx = IndicatorEngine.adx(highs, lows, closes, self.ADX_PERIOD)
        adx_val = float(adx[-1]) if len(adx) else 0.0

        # Bollinger bands for the latest bar (rolling window, computed directly).
        bb_window = closes[-self.BB_PERIOD:]
        bb_mid = float(np.mean(bb_window))
        bb_std = float(np.std(bb_window))
        bb_upper = bb_mid + self.BB_STD_DEV * bb_std
        bb_lower = bb_mid - self.BB_STD_DEV * bb_std

        current = float(closes[-1])
        prev_close = float(closes[-2])
        prev_open = float(opens[-2])
        current_open = float(opens[-1])
        z_score = (current - float(ema[-1])) / std

        # Hard trend veto: never fade a market with directional momentum.
        if adx_val > self.ADX_VETO:
            return None

        bullish_reversal = prev_close < prev_open and current > current_open and current > prev_close
        bearish_reversal = prev_close > prev_open and current < current_open and current < prev_close

        # BUY: oversold + stretched below the band + rejection -> snap back up
        if rsi_val <= self.RSI_OVERSOLD and current <= bb_lower and z_score <= -self.Z_SCORE_THRESHOLD and bullish_reversal:
            rsi_factor = (self.RSI_OVERSOLD - rsi_val) / self.RSI_OVERSOLD
            z_factor = min(1.0, (-z_score) / (self.Z_SCORE_THRESHOLD * 2))
            confidence = min(1.0, 0.5 + 0.3 * rsi_factor + 0.2 * z_factor)
            return {
                "direction": TradeDirection.BUY,
                "price": current,
                "stop_loss": None,
                "take_profit": None,
                "confidence": round(confidence, 4),
                "strength": SignalStrength.MODERATE,
                "regime": "ranging",
                "metadata": {
                    "rsi": rsi_val, "z_score": round(z_score, 3),
                    "adx": adx_val, "bb_lower": bb_lower, "bb_mid": bb_mid,
                },
            }

        # SELL: overbought + stretched above the band + rejection -> snap back down
        if rsi_val >= self.RSI_OVERBOUGHT and current >= bb_upper and z_score >= self.Z_SCORE_THRESHOLD and bearish_reversal:
            rsi_factor = (rsi_val - self.RSI_OVERBOUGHT) / (100.0 - self.RSI_OVERBOUGHT)
            z_factor = min(1.0, z_score / (self.Z_SCORE_THRESHOLD * 2))
            confidence = min(1.0, 0.5 + 0.3 * rsi_factor + 0.2 * z_factor)
            return {
                "direction": TradeDirection.SELL,
                "price": current,
                "stop_loss": None,
                "take_profit": None,
                "confidence": round(confidence, 4),
                "strength": SignalStrength.MODERATE,
                "regime": "ranging",
                "metadata": {
                    "rsi": rsi_val, "z_score": round(z_score, 3),
                    "adx": adx_val, "bb_upper": bb_upper, "bb_mid": bb_mid,
                },
            }

        return None

    def get_strategy_metadata(self) -> dict[str, Any]:
        meta = super().get_strategy_metadata()
        meta.update({
            "z_score_threshold": self.Z_SCORE_THRESHOLD,
            "rsi_oversold": self.RSI_OVERSOLD,
            "rsi_overbought": self.RSI_OVERBOUGHT,
            "adx_veto": self.ADX_VETO,
            "strategy_type": "counter_trend",
        })
        return meta