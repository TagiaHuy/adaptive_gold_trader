# ruff: noqa: TRY003, TRY300, TRY301
"""IndicatorEngine - Technical indicators for market analysis."""

from __future__ import annotations

from typing import Any

import numpy as np


def _validate_price(price: Any) -> float:
    """Validate and convert a price value."""
    try:
        p = float(price)
        if not np.isfinite(p) or p <= 0:
            raise ValueError(f"Invalid price: {price}")
        return p
    except (TypeError, ValueError) as e:
        raise ValueError(f"Price must be a positive number: {price}") from e


def _validate_index(index: Any, length: int) -> int:
    """Validate and normalize an array index."""
    try:
        idx = int(index)
        if idx < 0:
            idx = length + idx
        if idx < 0 or idx >= length:
            raise IndexError(f"Index {idx} out of range for length {length}")
        return idx
    except (TypeError, ValueError) as e:
        raise ValueError(f"Invalid index: {index}") from e


class IndicatorEngine:
    """Technical indicator engine for market analysis."""

    @staticmethod
    def ema(prices: np.ndarray, period: int, prev_ema: float | None = None) -> float:
        """Exponential Moving Average."""
        if len(prices) < period:
            raise ValueError(f"Need at least {period} price points for EMA calculation")
        multiplier = 2 / (period + 1)
        if prev_ema is None:
            prev_ema = np.mean(prices[:period])
        return float((prices[-1] * multiplier) + (prev_ema * (1 - multiplier)))

    @staticmethod
    def ema_array(prices: np.ndarray, period: int) -> np.ndarray:
        """Calculate EMA for entire price array."""
        if len(prices) < period:
            raise ValueError(f"Need at least {period} price points")
        multiplier = 2 / (period + 1)
        emas = np.full(len(prices), np.nan)
        emas[period - 1] = np.mean(prices[:period])
        for i in range(period, len(prices)):
            emas[i] = (prices[i] * multiplier) + (emas[i - 1] * (1 - multiplier))
        return emas

    @staticmethod
    def sma(prices: np.ndarray, period: int, prev_sma: float | None = None) -> float:
        """Simple Moving Average."""
        if len(prices) < period:
            raise ValueError(f"Need at least {period} price points for SMA calculation")
        return float(np.mean(prices[-period:]))

    @staticmethod
    def sma_array(prices: np.ndarray, period: int) -> np.ndarray:
        """Calculate SMA for entire price array."""
        if len(prices) < period:
            raise ValueError(f"Need at least {period} price points")
        smas = np.full(len(prices), np.nan)
        for i in range(period - 1, len(prices)):
            smas[i] = np.mean(prices[i - period + 1 : i + 1])
        return smas

    @staticmethod
    def rsi(prices: np.ndarray, period: int = 14, prev_up: float | None = None, 
            prev_down: float | None = None) -> tuple[float, float, float]:
        """Relative Strength Index."""
        if len(prices) < period + 1:
            raise ValueError(f"Need at least {period + 1} price points for RSI calculation")
        deltas = np.diff(prices[:period + 1])
        gains = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)
        if prev_up is None or prev_down is None:
            avg_gain = np.mean(gains)
            avg_loss = np.mean(losses)
        else:
            avg_gain = (prev_up * (period - 1) + gains[-1]) / period
            avg_loss = (prev_down * (period - 1) + losses[-1]) / period
        if avg_loss == 0:
            return 100.0, avg_gain, avg_loss
        rs = avg_gain / avg_loss
        rsi_val = 100 - (100 / (1 + rs))
        return float(rsi_val), float(avg_gain), float(avg_loss)

    @staticmethod
    def rsi_array(prices: np.ndarray, period: int = 14) -> np.ndarray:
        """Calculate RSI for entire price array."""
        if len(prices) < period + 1:
            raise ValueError(f"Need at least {period + 1} price points for RSI calculation")
        rsi_array = np.full(len(prices), np.nan)
        deltas = np.diff(prices[:period + 1])
        gains = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)
        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)
        if avg_loss == 0:
            rsi_array[period - 1] = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi_array[period - 1] = 100 - (100 / (1 + rs))
        for i in range(period, len(prices) - 1):
            delta = prices[i + 1] - prices[i]
            gain = max(delta, 0)
            loss = max(-delta, 0)
            avg_gain = (avg_gain * (period - 1) + gain) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
            if avg_loss == 0:
                rsi_array[i] = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi_array[i] = 100 - (100 / (1 + rs))
        return rsi_array

    @staticmethod
    def macd(prices: np.ndarray, fast_period: int = 12, slow_period: int = 26,
             signal_period: int = 9) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Moving Average Convergence Divergence."""
        if len(prices) < slow_period:
            raise ValueError(f"Need at least {slow_period} price points for MACD calculation")
        fast_ema = IndicatorEngine.ema_array(prices, fast_period)
        slow_ema = IndicatorEngine.ema_array(prices, slow_period)
        start = slow_period - fast_period
        macd_line = np.full(len(prices), np.nan)
        macd_line[start:] = fast_ema[start:] - slow_ema[start:]
        signal_data = macd_line[start:]
        if len(signal_data) < signal_period:
            signal_line = np.full(len(macd_line), np.nan)
        else:
            signal_line = IndicatorEngine.ema_array(signal_data, signal_period)
            signal_line_full = np.full(len(macd_line), np.nan)
            signal_line_full[start:] = signal_line
        histogram = np.full(len(macd_line), np.nan)
        histogram[start:] = macd_line[start:] - signal_line
        return macd_line, signal_line, histogram

    @staticmethod
    def bollinger_bands(prices: np.ndarray, period: int = 20,
                       std_dev: float = 2.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Bollinger Bands (arrays aligned to the input length, NaN-padded)."""
        if len(prices) < period:
            raise ValueError(f"Need at least {period} price points for Bollinger Bands")
        middle = IndicatorEngine.sma_array(prices, period)
        # Rolling std aligned to the SAME length as ``middle`` (NaN before the
        # first full window) so upper/lower broadcast correctly. The previous
        # version returned a shorter std array and always raised a shape error.
        stds = np.full(len(prices), np.nan)
        stds[period - 1:] = np.std(
            np.stack([prices[i - period + 1: i + 1] for i in range(period - 1, len(prices))]),
            axis=1,
        )
        upper = middle + (std_dev * stds)
        lower = middle - (std_dev * stds)
        return middle, upper, lower

    @staticmethod
    def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
        """Average True Range."""
        if len(high) < period + 1 or len(low) < period + 1 or len(close) < period + 1:
            raise ValueError(f"Need at least {period + 1} data points for ATR calculation")
        tr = np.zeros(len(close))
        tr[0] = high[0] - low[0]
        for i in range(1, len(close)):
            tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
        atr_values = np.full(len(close), np.nan)
        atr_values[period - 1] = np.mean(tr[:period])
        for i in range(period, len(close)):
            atr_values[i] = (atr_values[i - 1] * (period - 1) + tr[i]) / period
        return atr_values

    @staticmethod
    def adx(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
        """Average Directional Index."""
        if len(high) < period + 1 or len(low) < period + 1 or len(close) < period + 1:
            raise ValueError(f"Need at least {period + 1} data points for ADX calculation")
        plus_dm = np.zeros(len(high))
        minus_dm = np.zeros(len(low))
        for i in range(1, len(high)):
            if high[i] > high[i - 1]:
                plus_dm[i] = high[i] - high[i - 1]
            else:
                plus_dm[i] = 0
            if low[i] < low[i - 1]:
                minus_dm[i] = low[i - 1] - low[i]
            else:
                minus_dm[i] = 0
        tr = np.zeros(len(close))
        tr[0] = high[0] - low[0]
        for i in range(1, len(close)):
            tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
        plus_dm_smooth = np.full(len(close), np.nan)
        minus_dm_smooth = np.full(len(close), np.nan)
        tr_smooth = np.full(len(close), np.nan)
        plus_dm_smooth[period - 1] = np.sum(plus_dm[:period])
        minus_dm_smooth[period - 1] = np.sum(minus_dm[:period])
        tr_smooth[period - 1] = np.sum(tr[:period])
        for i in range(period, len(close)):
            plus_dm_smooth[i] = (plus_dm_smooth[i - 1] * (period - 1) + plus_dm[i]) / period
            minus_dm_smooth[i] = (minus_dm_smooth[i - 1] * (period - 1) + minus_dm[i]) / period
            tr_smooth[i] = (tr_smooth[i - 1] * (period - 1) + tr[i]) / period
        di_plus = 100 * (plus_dm_smooth / tr_smooth)
        di_minus = 100 * (minus_dm_smooth / tr_smooth)
        dx = 100 * np.abs(di_plus - di_minus) / (di_plus + di_minus)
        adx_values = IndicatorEngine.sma_array(dx, period)
        return adx_values
