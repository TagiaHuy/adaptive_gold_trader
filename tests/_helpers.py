"""Shared deterministic test helpers (no randomness)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.models import Candle, SymbolSpecification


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


def rising(n: int = 60) -> list[Candle]:
    out = []
    price = 2300.0
    for i in range(n):
        o = price
        c = price + 0.5
        h = max(o, c) + 0.2
        lo = min(o, c) - 0.2
        out.append(
            Candle(symbol="XAUUSD", timeframe="M5", open=round(o, 2),
                   high=round(h, 2), low=round(lo, 2), close=round(c, 2),
                   volume=100.0,
                   timestamp=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * i),
                   completed=True)
        )
        price = c
    return out


def flat(n: int = 60) -> list[Candle]:
    out = []
    for i in range(n):
        base = 2300.0 + (0.2 if i % 2 == 0 else -0.2)
        out.append(make_candle(i, base))
    return out


def zigzag(n: int = 90) -> list[Candle]:
    out = []
    for i in range(n):
        base = 2300.0 + i * 0.8 + (2.0 if i % 4 < 2 else -2.0)
        out.append(make_candle(i, base))
    return out


def spec() -> SymbolSpecification:
    return SymbolSpecification(
        symbol="XAUUSD", base_symbol="XAUUSD", digits=2, point=0.01,
        tick_size=0.01, tick_value=1.0, contract_size=100.0, volume_min=0.01,
        volume_max=100.0, volume_step=0.01, stop_level=10.0, freeze_level=0.0,
        trade_mode="full", currency_base="XAU", currency_profit="USD",
        currency_margin="USD",
    )
