"""TradingLoop - Continuous DEMO trading loop.

Wires MT5 market data → regime detection → strategy selection → risk
assessment → execution → position tracking → dashboard state.

Runs in a background daemon thread so it does not block the FastAPI server.
Live trading is disabled by design (ExecutionEngine rejects 'live' mode).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import traceback
from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.analysis.indicator_engine import IndicatorEngine
from app.adaptive.strategy_selector import StrategySelector, TradingStyle
from app.api.state import EngineState
from app.broker import MT5Adapter
from app.core.models import Candle, MarketRegime, SymbolSpecification, TradeDirection
from app.execution import ExecutionEngine, OrderBuilder
from app.execution.position_manager import PositionManager
from app.execution.types import FillingMode, OrderRequest
from app.market.gold_data_provider import GoldDataProvider
from app.risk.risk_manager import RiskManager
from app.strategies.strategy_registry import StrategyRegistry

_LOG = logging.getLogger("adaptive_gold_trader")

_SYMBOL = "XAUUSD"
_TIMEFRAME = "M1"
_LOOP_INTERVAL_SECONDS = 5.0
_CANDLE_COUNT = 100
_CONF_EXIT_LOW = 0.30    # below -> confidence stop-loss exit (close position)
_CONF_TP_HIGH = 0.85     # above + in profit -> confidence take-profit
_TIMEFRAMES = ["M1", "M5", "M15", "H1", "H4", "D1"]
# Trading-style → timeframes and TradingStyle mapping for multi-style mode.
_STYLE_TIMEFRAMES = {
    "scalping": ["M1", "M5"],
    "intraday": ["M15", "H1"],
    "swing": ["H4", "D1"],
}
_STYLE_MAP = {
    "scalping": TradingStyle.SCALPING,
    "intraday": TradingStyle.INTRADAY,
    "swing": TradingStyle.SWING,
    "adaptive": TradingStyle.ADAPTIVE,
}


def _mt5_rates_to_candles(symbol: str, timeframe: str, rates: Any) -> list[Candle]:
    """Convert MT5 rate arrays (from copy_rates_from_pos) into Candle list."""
    if rates is None or len(rates) == 0:
        return []
    candles: list[Candle] = []
    for r in rates:
        try:
            candles.append(
                Candle(
                    symbol=symbol,
                    timeframe=timeframe,
                    open=float(r["open"]),
                    high=float(r["high"]),
                    low=float(r["low"]),
                    close=float(r["close"]),
                    volume=float(r["tick_volume"]),
                    timestamp=datetime.fromtimestamp(int(r["time"]), tz=UTC),
                    completed=True,
                )
            )
        except Exception:
            _LOG.warning("skipping malformed MT5 rate bar: %r", r)
            continue
    return candles


class TradingLoop:
    """Background trading loop for DEMO mode."""

    def __init__(
        self,
        state: EngineState,
        *,
        symbol: str | None = None,
        timeframe: str = _TIMEFRAME,
        interval_seconds: float = _LOOP_INTERVAL_SECONDS,
    ) -> None:
        self._state = state
        self._timeframe = timeframe
        self._interval = interval_seconds

        self._broker = MT5Adapter()  # loads .env
        # Symbol: explicit arg > persisted state > .env MARKET_SYMBOL > default.
        resolved = symbol or state.symbol or os.getenv("MARKET_SYMBOL") or _SYMBOL
        self._symbol = str(resolved).strip()
        self._state.symbol = self._symbol

        self._data_provider = GoldDataProvider(symbol=self._symbol, timeframe=timeframe)
        self._registry = StrategyRegistry()
        self._selector = StrategySelector()
        self._risk = RiskManager.default()
        self._builder = OrderBuilder(
            symbol=self._symbol,
            deviation_points=10,
            filling_mode=FillingMode.IOC,
        )
        self._engine = ExecutionEngine(executor=self._broker, mode="demo")
        self._positions = PositionManager()
        # Confidence tracking for open positions: ticket -> entry/current confidence.
        self._trade_confidence: dict[int, dict[str, Any]] = {}
        # Persistent trade journal (one JSON record per closed trade) for backtesting.
        self._trade_log_path = os.path.join("data", "trade_history.jsonl")

        self._running = False
        self._thread: threading.Thread | None = None
        self._last_equity: float | None = None
        self._last_account_attempt: tuple | None = None
        self._market_closed_until: float = 0.0

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Start the background trading loop."""
        if self._running:
            _LOG.warning("trading loop already running")
            return
        _LOG.info("initializing MT5 broker adapter")
        self._broker.initialize()
        # Backfill credentials only when no persisted account was loaded.
        if not self._state.account_password:
            login, pw, server = self._broker.current_credentials()
            self._state.account_login = login
            self._state.account_password = pw
            self._state.account_server = server
        self._load_persisted_trades()
        self._backfill_history_from_mt5()
        self._running = True
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="trading-loop"
        )
        self._thread.start()
        self._state.add_log("info", "trading loop started (DEMO)")

    def stop(self) -> None:
        """Stop the background trading loop."""
        if not self._running:
            return
        _LOG.info("stopping trading loop")
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=10.0)
            self._thread = None
        try:
            self._broker.shutdown()
        except Exception as exc:
            _LOG.warning("error shutting down broker: %s", exc)
        self._state.add_log("info", "trading loop stopped")

    @property
    def is_running(self) -> bool:
        return self._running

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def _run(self) -> None:
        _LOG.info("trading loop thread started")
        while self._running:
            try:
                if not self._state.paused and not self._state.emergency_stop:
                    self._tick()
            except Exception as exc:
                _LOG.exception("trading loop tick failed: %s", exc)
                tb = traceback.format_exc()
                self._state.add_log("error", f"loop tick failed: {exc}\n{tb}")
            time.sleep(self._interval)

    def _refresh_state(self) -> None:
        """Refresh account + positions from the broker on every tick.

        Called regardless of whether a trading signal was generated so that
        manually-placed or externally-managed orders always appear in the
        dashboard.
        """
        account = self._broker.get_account_info()
        if account:
            equity = float(account.get("equity", 0.0))
            free_margin = float(account.get("margin_free", equity))
            self._state.account = {
                "login": int(account.get("login", 0)),
                "name": str(account.get("name", "")),
                "balance": float(account.get("balance", 0.0)),
                "equity": equity,
                "free_margin": free_margin,
                "margin": float(account.get("margin", 0.0)),
                "currency": str(account.get("currency", "USD")),
                "server": str(account.get("server", "")),
            }
            self._state.add_equity_point(equity)

        broker_positions = self._broker.get_positions(self._symbol)
        # Record any positions that closed since the last tick (before pruning).
        self._detect_closed_trades(broker_positions)
        positions_out: list[dict[str, Any]] = []
        for p in broker_positions:
            entry = {
                "ticket": str(p.get("ticket", "")),
                "symbol": p.get("symbol", self._symbol),
                "type": p.get("type", ""),
                "volume": float(p.get("volume", 0.0)),
                "price_open": float(p.get("price_open", 0.0)),
                "sl": float(p.get("sl", 0.0)) if p.get("sl") else None,
                "tp": float(p.get("tp", 0.0)) if p.get("tp") else None,
                "profit": float(p.get("profit", 0.0)),
            }
            cf = self._trade_confidence.get(int(p.get("ticket", 0)))
            if cf is not None:
                entry["confidence"] = float(cf.get("current_confidence", 0.5))
                entry["entry_confidence"] = float(cf.get("entry_confidence", 0.5))
                entry["confidence_decision"] = cf.get("decision", "holding")
            positions_out.append(entry)
        self._state.positions = positions_out

    def _refresh_timeframe_context(self) -> None:
        """Compute a simple multi-timeframe trend summary from MT5."""
        mt5 = __import__("MetaTrader5")
        tf_map = {
            "M1": mt5.TIMEFRAME_M1,
            "M5": mt5.TIMEFRAME_M5,
            "M15": mt5.TIMEFRAME_M15,
            "M30": mt5.TIMEFRAME_M30,
            "H1": mt5.TIMEFRAME_H1,
            "H4": mt5.TIMEFRAME_H4,
            "D1": mt5.TIMEFRAME_D1,
        }
        context: dict[str, Any] = {}
        for tf in _TIMEFRAMES:
            const = tf_map.get(tf)
            if const is None:
                continue
            try:
                rates = mt5.copy_rates_from_pos(self._symbol, const, 0, 50)
            except Exception:
                continue
            if rates is None or len(rates) < 2:
                continue
            last_close = float(rates[-1]["close"])
            ref_idx = -20 if len(rates) >= 20 else 0
            ref_close = float(rates[ref_idx]["close"])
            if last_close > ref_close:
                trend = "up"
            elif last_close < ref_close:
                trend = "down"
            else:
                trend = "flat"
            change_pct = (
                (last_close - ref_close) / ref_close * 100.0 if ref_close else 0.0
            )
            context[tf] = {
                "close": round(last_close, 2),
                "trend": trend,
                "change_pct": round(change_pct, 3),
            }
        self._state.set_timeframe_context(context)

    def _sync_symbol(self) -> None:
        """Sync the trading symbol from state and rebuild symbol-dependent helpers."""
        new_symbol = str(self._state.symbol).strip()
        if not new_symbol or new_symbol == self._symbol:
            return
        self._symbol = new_symbol
        self._market_closed_until = 0.0
        self._data_provider = GoldDataProvider(symbol=new_symbol, timeframe=self._timeframe)
        self._builder = OrderBuilder(
            symbol=new_symbol, deviation_points=10, filling_mode=FillingMode.IOC
        )
        self._state.add_log("info", f"market changed to {new_symbol}")

    def _sync_account(self) -> None:
        """Switch the MT5 account if the credentials in state have changed."""
        desired_login = self._state.account_login
        if not desired_login:
            return
        cur_login, cur_pw, cur_server = self._broker.current_credentials()
        desired = (
            int(desired_login),
            self._state.account_password or cur_pw,
            self._state.account_server or cur_server,
        )
        if desired == (cur_login, cur_pw, cur_server):
            return
        ok = self._broker.reconnect(
            login=desired[0],
            password=desired[1],
            server=desired[2],
            path=self._state.account_path or None,
        )
        if ok:
            self._state.account_password = desired[1]
            self._state.account_server = desired[2]
            self._state.add_log(
                "info", f"switched to account {desired[0]} on {desired[2]}"
            )
        else:
            err = getattr(self._broker, "_last_error", "") or "check credentials/server"
            self._state.add_log(
                "error", f"failed to switch to account {desired[0]}: {err}"
            )
            # Revert to the working account so a failed switch isn't retried.
            self._state.account_login = cur_login
            self._state.account_password = cur_pw
            self._state.account_server = cur_server

    def _tick(self) -> None:
        """Single iteration of the trading loop."""
        self._sync_symbol()
        self._sync_account()
        tick = self._broker.get_tick(self._symbol)
        if tick is None:
            return
        self._state.market = {
            "symbol": self._symbol,
            "bid": tick.bid,
            "ask": tick.ask,
            "spread": round(tick.spread, 5),
            "timestamp": tick.timestamp.isoformat(),
            "session": "closed" if self._market_is_closed() else "open",
        }
        self._refresh_state()
        self._refresh_timeframe_context()
        self._manage_positions(tick)
        self._monitor_confidence(tick)
        self._evaluate_bots(tick)
        self._state.market["session"] = (
            "closed" if self._market_is_closed() else "open"
        )

    def _evaluate_bots(self, tick: Any) -> None:
        """Evaluate every enabled style bot on its own timeframes.

        Each trading style (scalping / intraday / swing) is its own "bot" that
        runs the full signal -> risk -> execute pipeline. Enabled bots are
        controlled by the per-bot flag in state.bots, and each bot reports its
        latest planning into state.bot_planning[style] for the dashboard.
        """
        enabled_styles = [
            style
            for style in _STYLE_TIMEFRAMES
            if bool(self._state.bots.get(style, {}).get("enabled", False))
        ]
        if not enabled_styles:
            return
        spec = self._broker.get_symbol_spec(self._symbol)
        if spec is None:
            return
        total = max(
            1,
            sum(
                int(self._state.bots.get(s, {}).get("max_orders", 2))
                for s in enabled_styles
            ),
        )
        risk = RiskManager.default_with_positions(total)
        for style in enabled_styles:
            try:
                self._evaluate_one_style(
                    style, _STYLE_TIMEFRAMES[style], tick, spec, risk
                )
            except Exception as exc:
                _LOG.warning("style bot %s failed: %s", style, exc)
                self._state.bot_planning[style] = {
                    "style": style,
                    "decision": "error",
                    "intent": "[%s] error: %s" % (style, exc),
                }
                continue
            # Snapshot this bot's latest planning into its dedicated slot and
            # mirror the last bot into the legacy summary (strategy) fields.
            plan = dict(self._state.planning)
            self._state.bot_planning[style] = plan
            self._state.strategy = {
                "style": style,
                "regime": plan.get("regime", ""),
                "regime_confidence": plan.get("regime_confidence", 0.0),
                "selected_strategies": plan.get("selected_strategies", []),
            }

    def _count_positions_by_style(self, style: str) -> int:
        """Count open positions + pending orders tagged with the given style."""
        positions = self._broker.get_positions(self._symbol)
        count = sum(
            1 for p in positions if str(p.get("comment", "")).startswith(style)
        )
        orders = self._broker.get_pending_orders(self._symbol)
        count += sum(
            1 for o in orders if str(o.get("comment", "")).startswith(style)
        )
        return count

    def _market_is_closed(self) -> bool:
        """True while the broker last reported the market closed (with backoff)."""
        return time.time() < self._market_closed_until

    def _position_style(self, pos: dict[str, Any]) -> str | None:
        """Resolve which bot a position belongs to from its order comment tag."""
        comment = str(pos.get("comment", "")).lower()
        for style in _STYLE_TIMEFRAMES:
            if comment.startswith(style):
                return style
        return None

    def _compute_atr(
        self,
        candles: list[Candle],
        period: int = 14,
    ) -> float | None:
        """Average True Range over the given candles (in price units)."""
        if len(candles) < period + 1:
            return None
        highs = np.array([c.high for c in candles], dtype=float)
        lows = np.array([c.low for c in candles], dtype=float)
        closes = np.array([c.close for c in candles], dtype=float)
        atr = IndicatorEngine.atr(highs, lows, closes, period)
        value = float(atr[-1]) if np.isfinite(atr[-1]) else 0.0
        return value if value > 0 else None

    def _get_style_candles(self, style: str) -> list[Candle]:
        """Fetch the latest candles for a style's primary timeframe (MT5)."""
        timeframes = _STYLE_TIMEFRAMES.get(style) or ["M1"]
        tf = timeframes[0]
        mt5 = __import__("MetaTrader5")
        tf_map = {
            "M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15,
            "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1,
        }
        const = tf_map.get(tf)
        if const is None:
            return []
        try:
            rates = mt5.copy_rates_from_pos(self._symbol, const, 0, _CANDLE_COUNT)
        except Exception:
            return []
        return _mt5_rates_to_candles(self._symbol, tf, rates)

    def _calculate_best_entry(
        self,
        direction: TradeDirection,
        tick: Any,
        atr_value: float,
        spec: Any,
        limit_orders: bool,
        limit_offset: float,
        style: str,
    ) -> float:
        """Calculate the best price to place an order for the direction/style.

        Market orders take the correct side of the book (ask for BUY, bid for
        SELL). Limit orders wait for a volatility-based pullback (tight for
        scalping, deeper for swing), never closer than the configured offset.
        """
        digits = int(getattr(spec, "digits", 2) or 2)
        point = float(getattr(spec, "point", 0.01) or 0.01)
        bid = float(tick.bid)
        ask = float(tick.ask)

        if not limit_orders:
            price = ask if direction == TradeDirection.BUY else bid
            return round(price, digits)

        pullback_factor = {"scalping": 0.15, "intraday": 0.30, "swing": 0.50}.get(
            style, 0.25
        )
        pullback = max(atr_value * pullback_factor, float(limit_offset), point)
        if direction == TradeDirection.BUY:
            price = bid - pullback
        else:
            price = ask + pullback
        return round(price, digits)

    def _compute_best_stops(
        self,
        direction: TradeDirection,
        entry: float,
        candles: list[Candle],
        atr: float,
        digits: int = 2,
    ) -> tuple[float, float]:
        """Calculate the best stop-loss / take-profit from market structure.

        Places the stop just beyond the recent swing (with an ATR buffer) and
        targets the opposite swing or a measured move, clamped to sane ATR
        bounds and a minimum reward:risk of ~1.5.
        """
        lookback = min(len(candles), 30)
        if atr <= 0 or lookback < 3:
            if direction == TradeDirection.BUY:
                return round(entry * 0.995, digits), round(entry * 1.01, digits)
            return round(entry * 1.005, digits), round(entry * 0.99, digits)

        recent = candles[-lookback:]
        swing_high = max(c.high for c in recent)
        swing_low = min(c.low for c in recent)
        buffer = atr * 0.5

        if direction == TradeDirection.BUY:
            sl = swing_low - buffer
            sl = max(sl, entry - atr * 3.0)   # cap max risk at 3x ATR
            sl = min(sl, entry - atr * 0.5)   # keep at least 0.5x ATR away
            risk = entry - sl
            tp = max(swing_high, entry + risk * 1.5)  # next resistance or measured move
            tp = max(tp, entry + atr * 2.0)           # at least 2x ATR of room
            tp = min(tp, entry + atr * 8.0)           # cap the target
        else:
            sl = swing_high + buffer
            sl = min(sl, entry + atr * 3.0)
            sl = max(sl, entry + atr * 0.5)
            risk = sl - entry
            tp = min(swing_low, entry - risk * 1.5)
            tp = min(tp, entry - atr * 2.0)
            tp = max(tp, entry - atr * 8.0)

        return round(sl, digits), round(tp, digits)

    def _evaluate_one_style(
        self,
        style: str,
        timeframes: list[str],
        tick: Any,
        spec: Any,
        risk: RiskManager,
    ) -> None:
        """Run the full signal→risk→execute pipeline for one trading style."""
        if self._market_is_closed():
            self._state.planning = {
                "timestamp": datetime.now(UTC).isoformat(),
                "style": style,
                "decision": "market_closed",
                "intent": f"[{style}] market closed — waiting for an open session",
            }
            return
        bot_cfg = self._state.bots.get(style, {})
        limit_orders = bool(bot_cfg.get("limit_orders_enabled", False))
        limit_offset = float(bot_cfg.get("limit_order_offset", 1.0))
        limit = int(bot_cfg.get("max_orders", 2))
        open_count = self._count_positions_by_style(style)
        if open_count >= limit:
            self._state.planning = {
                "timestamp": datetime.now(UTC).isoformat(),
                "style": style,
                "decision": "style_limit",
                "intent": f"[{style}] at position limit ({open_count}/{limit}). Skipping.",
            }
            return

        mt5 = __import__("MetaTrader5")
        tf_map = {
            "M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
            "M15": mt5.TIMEFRAME_M15, "M30": mt5.TIMEFRAME_M30,
            "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1,
        }
        candles_by_tf: dict[str, list[Candle]] = {}
        for tf in timeframes:
            const = tf_map.get(tf)
            if const is None:
                continue
            try:
                rates = mt5.copy_rates_from_pos(self._symbol, const, 0, _CANDLE_COUNT)
            except Exception:
                continue
            cs = _mt5_rates_to_candles(self._symbol, tf, rates)
            if len(cs) >= 50:
                candles_by_tf[tf] = cs
        if not candles_by_tf:
            return
        primary_tf = timeframes[0] if timeframes[0] in candles_by_tf else next(iter(candles_by_tf))
        candles = candles_by_tf[primary_tf]
        # Strategies hardcode the "M1" key when reading candles. Alias the
        # style's primary timeframe under "M1" so each style analyses its own TF.
        candles_by_tf["M1"] = candles

        from app.analysis.regime_detector import RegimeDetector

        detector = RegimeDetector()
        regime_result = detector.detect(candles)
        regime = regime_result.regime

        self._state.planning = {
            "timestamp": datetime.now(UTC).isoformat(),
            "style": style,
            "timeframes": list(candles_by_tf.keys()),
            "regime": str(regime),
            "regime_confidence": round(regime_result.confidence, 3),
            "selected_strategies": [],
            "signals": {},
            "best_signal": None,
            "risk_assessment": {},
            "decision": "waiting_for_signal",
            "intent": f"[{style}] regime {str(regime)}; selecting strategies...",
        }

        enabled = set(self._registry.get_enabled().keys())
        trading_style = _STYLE_MAP.get(style, TradingStyle.ADAPTIVE)
        selected = self._selector.select_strategies(
            regime=regime,
            trading_style=trading_style,
            available_strategies=enabled,
            all_strategies=self._registry.get_all(),
        )
        self._state.planning["selected_strategies"] = sorted(selected)
        self._state.planning["intent"] = f"[{style}] evaluating {len(selected)} strategies..."

        latest_candle = candles[-1]
        signals: dict[str, dict[str, Any]] = {}
        for name in selected:
            strategy = self._registry.get(name)
            if strategy is None or not strategy.enabled:
                continue
            try:
                sig = strategy.generate_signal(
                    candle=latest_candle,
                    candles_by_timeframe=candles_by_tf,
                    data_provider=self._data_provider,
                )
                if sig is not None:
                    signals[name] = sig
            except Exception as exc:
                _LOG.warning("strategy %s signal error: %s", name, exc)

        self._state.planning["signals"] = {
            str(n): {
                "direction": str(s.get("direction", "")),
                "price": s.get("price"),
                "stop_loss": s.get("stop_loss"),
                "take_profit": s.get("take_profit"),
                "confidence": s.get("confidence"),
            }
            for n, s in signals.items()
        }
        if not signals:
            self._state.planning["decision"] = "no_signal"
            self._state.planning["intent"] = f"[{style}] no signal. Waiting for a setup."
            return

        best_name, best_sig = max(
            signals.items(), key=lambda kv: float(kv[1].get("confidence", 0.0))
        )
        direction_raw = best_sig["direction"]
        direction = (
            direction_raw
            if isinstance(direction_raw, TradeDirection)
            else TradeDirection(direction_raw)
        )
        signal_price = float(best_sig["price"])
        confidence = float(best_sig.get("confidence", 0.0))
        digits = int(getattr(spec, "digits", 2) or 2)

        # Volatility reference (price units) used for stops AND the smart entry.
        atr_value = self._compute_atr(candles) or (signal_price * 0.005)

        # Calculate the best price to place the order:
        #  - market orders use the correct side of the book (ask for BUY / bid for SELL)
        #  - limit orders wait for a volatility-based pullback for a better fill
        entry_price = self._calculate_best_entry(
            direction, tick, atr_value, spec, limit_orders, limit_offset, style
        )

        # Calculate the BEST stop-loss / take-profit from market structure
        # (recent swing highs/lows with an ATR buffer), not fixed multiples.
        stop_loss, take_profit = self._compute_best_stops(
            direction, entry_price, candles, atr_value, digits
        )
        stop_loss = round(float(stop_loss), digits)
        take_profit = round(float(take_profit), digits)

        # Spread filter (critical for scalping): skip signals whose broker
        # spread is too large relative to the intended stop distance.
        stop_distance = abs(entry_price - stop_loss)
        max_spread_ratio = 0.4 if style == "scalping" else 0.75
        if stop_distance > 0 and tick.spread > max_spread_ratio * stop_distance:
            self._state.planning["decision"] = "spread_too_wide"
            self._state.planning["intent"] = (
                f"[{style}] spread {tick.spread:.2f} too wide vs stop "
                f"{stop_distance:.2f} — skipped"
            )
            return

        self._state.planning["best_signal"] = {
            "strategy": best_name,
            "direction": str(direction),
            "price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "confidence": confidence,
        }
        self._state.planning["intent"] = (
            f"[{style}] {best_name}: {str(direction).upper()} @ {entry_price} "
            f"(conf {confidence:.2f}). Running risk checks..."
        )

        account = self._broker.get_account_info()
        equity = float(account.get("equity", 0.0))
        free_margin = float(account.get("margin_free", equity))
        spread_points = round(tick.spread / spec.point) if spec.point > 0 else 0.0
        atr = regime_result.trend_strength
        session = self._data_provider.classify_session()

        decision = risk.assess(
            symbol=self._symbol,
            direction=direction,
            entry=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            equity=equity,
            spec=spec,
            spread_points=spread_points,
            session=session,
            atr=atr,
            now=datetime.now(UTC),
            existing_positions=self._broker.get_positions(self._symbol),
            free_margin=free_margin,
            strategy_name=best_name,
        )
        self._state.risk = {
            "approved": decision.approved,
            "approved_volume": decision.approved_volume,
            "risk_amount": decision.risk_amount,
            "risk_percent": round(decision.risk_percent, 4),
            "rejection_reason": decision.rejection_reason,
            "checks_passed": decision.checks_passed,
            "checks_failed": decision.checks_failed,
        }
        self._state.planning["risk_assessment"] = {
            "approved": decision.approved,
            "approved_volume": decision.approved_volume,
            "rejection_reason": decision.rejection_reason,
            "checks_passed": decision.checks_passed,
            "checks_failed": decision.checks_failed,
        }
        if not decision.approved or decision.approved_volume <= 0:
            self._state.planning["decision"] = "risk_rejected"
            self._state.planning["intent"] = (
                f"[{style}] BLOCKED by risk: {decision.rejection_reason}"
            )
            return

        self._state.planning["decision"] = "executing"
        self._state.planning["intent"] = (
            f"[{style}] EXECUTING {str(direction).upper()} {decision.approved_volume} "
            f"{self._symbol} @ {entry_price} (SL {stop_loss}, TP {take_profit})"
        )

        if self._market_is_closed():
            self._state.planning["decision"] = "market_closed"
            self._state.planning["intent"] = (
                f"[{style}] market closed — waiting for an open session"
            )
            return
        order = self._builder.build(
            direction=direction,
            volume=decision.approved_volume,
            spec=spec,
            price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            strategy=best_name,
            comment=f"{style}_{str(regime)}",
        )
        if limit_orders:
            result = self._broker.place_limit_order(order, entry_price)
        else:
            result = self._engine.execute(
                order,
                risk_approved=True,
                system_ready=True,
                market_bid=tick.bid,
                market_ask=tick.ask,
            )
        reason_text = str(result.reason or "")
        market_closed = "market" in reason_text.lower() and "closed" in reason_text.lower()
        if market_closed:
            self._market_closed_until = time.time() + 60.0
        self._state.record_execution(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "internal_id": order.internal_id,
                "broker_ticket": result.broker_ticket,
                "status": "market_closed" if market_closed else str(result.status),
                "filled_volume": result.filled_volume,
                "avg_price": result.avg_price,
                "reason": result.reason,
                "strategy": best_name,
                "style": style,
                "direction": str(direction),
            }
        )
        if result.is_filled and result.broker_ticket:
            self._positions.open_from_result(order, result)
            self._trade_confidence[int(result.broker_ticket)] = {
                "style": style,
                "strategy": best_name,
                "direction": str(direction),
                "entry_time": datetime.now(UTC).isoformat(),
                "entry_price": float(result.avg_price or entry_price),
                "volume": float(result.filled_volume),
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "risk_amount": float(getattr(decision, "risk_amount", 0.0) or 0.0),
                "risk_percent": float(getattr(decision, "risk_percent", 0.0) or 0.0),
                "entry_confidence": confidence,
                "current_confidence": confidence,
                "decision": "holding",
            }
            self._state.planning["decision"] = "filled"
            self._state.planning["intent"] = (
                f"[{style}] ORDER FILLED: {result.filled_volume} {self._symbol} "
                f"@ {result.avg_price} (ticket {result.broker_ticket})"
            )
        elif str(result.status) == "open":
            self._state.planning["decision"] = "limit_placed"
            self._state.planning["intent"] = (
                f"[{style}] LIMIT ORDER PLACED @ {entry_price} "
                f"(ticket {result.broker_ticket})"
            )
        elif market_closed:
            self._state.planning["decision"] = "market_closed"
            self._state.planning["intent"] = (
                f"[{style}] market closed — waiting for an open session"
            )
        else:
            self._state.planning["decision"] = "rejected"
            self._state.planning["intent"] = (
                f"Order {result.status}: {result.reason or 'no fill'}"
            )

    # ------------------------------------------------------------------
    # Position management (proactive breakeven + trailing stop)
    # ------------------------------------------------------------------
    def _manage_positions(self, tick: Any) -> None:
        """Adaptively manage every open position's SL/TP in real time."""
        positions = self._broker.get_positions(self._symbol)
        if not positions:
            return
        spec = self._broker.get_symbol_spec(self._symbol)
        candle_cache: dict[str, list[Candle]] = {}
        for pos in positions:
            try:
                self._manage_one_position(pos, tick, spec, candle_cache)
            except Exception as exc:
                _LOG.warning("position mgmt error: %s", exc)

    def _manage_one_position(
        self,
        pos: dict[str, Any],
        tick: Any,
        spec: Any = None,
        candle_cache: dict[str, list[Candle]] | None = None,
    ) -> None:
        """Re-calculate and ratchet SL/TP from market structure in real time.

        Each tick we recompute the structural stop/target, fold in breakeven
        and trailing, and only push changes that actually help:
          * stop-loss is ratcheted (never moved backwards)
          * take-profit is extended (never shrunk) toward the structural target
        """
        try:
            ticket = int(pos.get("ticket", 0))
        except (TypeError, ValueError):
            return
        if ticket == 0:
            return
        style = self._position_style(pos)
        cfg = self._state.bots.get(style, {}) if style else {}
        if not cfg.get("trade_management_enabled", True):
            return
        digits = int(getattr(spec, "digits", 2) or 2) if spec is not None else 2
        point = float(getattr(spec, "point", 0.01) or 0.01) if spec is not None else 0.01
        ptype = int(pos.get("type", 0))  # 0=BUY, 1=SELL
        entry = float(pos.get("price_open", 0.0))
        if entry <= 0:
            return
        current_sl = pos.get("sl")
        current_tp = pos.get("tp")

        # Fresh candles + ATR for this style (cached for the tick).
        style_key = style or "scalping"
        cache = candle_cache if candle_cache is not None else {}
        candles = cache.get(style_key)
        if candles is None:
            candles = self._get_style_candles(style_key)
            cache[style_key] = candles
        atr = self._compute_atr(candles) or 0.0

        direction = TradeDirection.BUY if ptype == 0 else TradeDirection.SELL
        if ptype == 0:
            profit_price = float(tick.bid) - entry
            current_price = float(tick.bid)
        else:
            profit_price = entry - float(tick.ask)
            current_price = float(tick.ask)

        # Per-bot thresholds are price-unit floors; scale to volatility so the
        # breakeven/trailing behave sensibly on any instrument (gold, BTC, ...).
        be = max(float(cfg.get("breakeven_points", 1.5)), atr * 0.5 if atr > 0 else 0.0)
        ts = max(float(cfg.get("trailing_start_points", 2.5)), atr * 0.8 if atr > 0 else 0.0)
        td = max(float(cfg.get("trailing_distance", 1.5)), atr * 0.5 if atr > 0 else 0.0)

        if atr > 0:
            struct_sl, struct_tp = self._compute_best_stops(
                direction, entry, candles, atr, digits
            )
        else:
            struct_sl = float(current_sl) if current_sl else None
            struct_tp = float(current_tp) if current_tp else None

        # ----- stop-loss: ratchet to the most protective valid level -----
        cur_sl = float(current_sl) if current_sl else None
        candidates: list[float] = []
        if struct_sl is not None:
            candidates.append(struct_sl)
        if profit_price >= be:
            candidates.append(entry)  # breakeven
        if profit_price >= ts:
            trail = max(td, atr * 0.6 if atr > 0 else td)
            candidates.append(current_price - trail if ptype == 0 else current_price + trail)

        new_sl = cur_sl
        if candidates:
            if ptype == 0:
                cand = max(candidates)
                cand = min(cand, current_price - (atr * 0.1 if atr > 0 else point))
                if cur_sl is None or cand > cur_sl:
                    new_sl = cand
            else:
                cand = min(candidates)
                cand = max(cand, current_price + (atr * 0.1 if atr > 0 else point))
                if cur_sl is None or cand < cur_sl:
                    new_sl = cand
        if new_sl is not None:
            new_sl = round(new_sl, digits)

        # ----- take-profit: extend (never shrink) toward the structural target -----
        cur_tp = float(current_tp) if current_tp else None
        new_tp = cur_tp
        if struct_tp is not None:
            if ptype == 0:
                if cur_tp is None or struct_tp > cur_tp:
                    new_tp = struct_tp
            else:
                if cur_tp is None or struct_tp < cur_tp:
                    new_tp = struct_tp
        if new_tp is not None:
            new_tp = round(new_tp, digits)

        # ----- apply only meaningful changes -----
        min_sl_move = max(point, atr * 0.1 if atr > 0 else point)
        min_tp_move = max(point, atr * 0.5 if atr > 0 else point)
        sl_changed = new_sl is not None and (
            cur_sl is None or abs(new_sl - cur_sl) >= min_sl_move
        )
        tp_changed = new_tp is not None and (
            cur_tp is None or abs(new_tp - cur_tp) >= min_tp_move
        )
        if not (sl_changed or tp_changed):
            return
        if new_sl is None and cur_sl is None:
            return  # nothing valid to protect with a stop yet

        sl_arg = new_sl if new_sl is not None else cur_sl
        tp_arg = new_tp if new_tp is not None else cur_tp
        ok = self._broker.modify_position(ticket, sl_arg, tp_arg)
        if ok:
            parts = []
            if sl_changed and new_sl is not None:
                parts.append("SL->%s" % new_sl)
            if tp_changed and new_tp is not None:
                parts.append("TP->%s" % new_tp)
            if parts:
                self._state.add_log("info", "%s (ticket %s)" % (" ".join(parts), ticket))

    # ------------------------------------------------------------------
    # Confidence monitoring (confidence-based exit management)
    # ------------------------------------------------------------------
    def _monitor_confidence(self, tick: Any) -> None:
        """Recompute confidence for every open position and act on it."""
        positions = self._broker.get_positions(self._symbol)
        if not positions:
            return
        tf_ctx = self._state.timeframe_context or {}
        for pos in positions:
            try:
                self._update_one_position_confidence(pos, tick, tf_ctx)
            except Exception as exc:
                _LOG.warning("confidence monitor error: %s", exc)

    def _update_one_position_confidence(
        self,
        pos: dict[str, Any],
        tick: Any,
        tf_ctx: dict[str, Any],
    ) -> None:
        """Compute the current confidence for one position and decide an exit.

        Confidence blends the signal's entry confidence, current trend
        alignment and unrealised P/L, then:
          * current < _CONF_EXIT_LOW  -> close (confidence stop-loss)
          * current >= _CONF_TP_HIGH and in profit -> close (take profit)
        """
        ticket = int(pos.get("ticket", 0))
        if ticket == 0:
            return
        conf = self._trade_confidence.get(ticket)
        if conf is None:
            # Position opened externally / before tracking: seed with defaults.
            ptype = int(pos.get("type", 0))
            conf = {
                "style": self._position_style(pos),
                "direction": "buy" if ptype == 0 else "sell",
                "stop_loss": float(pos.get("sl", 0.0)) if pos.get("sl") else None,
                "take_profit": float(pos.get("tp", 0.0)) if pos.get("tp") else None,
                "entry_confidence": 0.5,
                "current_confidence": 0.5,
                "decision": "holding",
            }
            self._trade_confidence[ticket] = conf

        if conf.get("decision") == "exit_failed":
            return  # close already attempted; rely on the hard SL/TP

        entry_conf = float(conf.get("entry_confidence", 0.5))
        entry = float(pos.get("price_open", 0.0))
        ptype = int(pos.get("type", 0))  # 0=BUY, 1=SELL
        direction = 1 if ptype == 0 else -1

        if ptype == 0:
            pnl_price = float(tick.bid) - entry
        else:
            pnl_price = entry - float(tick.ask)

        sl = conf.get("stop_loss")
        stop_distance = abs(entry - float(sl)) if sl else 0.0
        if stop_distance > 0:
            profit_score = max(0.0, min(1.0, 0.5 + 0.5 * (pnl_price / stop_distance)))
        else:
            profit_score = 0.5

        trend_score = self._trend_alignment(tf_ctx, direction)
        current = max(
            0.0,
            min(1.0, 0.40 * entry_conf + 0.35 * trend_score + 0.25 * profit_score),
        )

        conf["current_confidence"] = round(current, 4)
        conf["trend_score"] = round(trend_score, 4)
        conf["profit_score"] = round(profit_score, 4)
        conf["pnl_price"] = round(pnl_price, 2)

        if current < _CONF_EXIT_LOW:
            self._exit_position(ticket, "confidence_stop_loss")
            return
        if current >= _CONF_TP_HIGH and profit_score >= 0.70:
            self._exit_position(ticket, "confidence_take_profit")
            return
        conf["decision"] = "holding"

    def _trend_alignment(self, tf_ctx: dict[str, Any], direction: int) -> float:
        """0..1 alignment of a position direction with the multi-TF trend."""
        weighted = 0.0
        total = 0.0
        for tf, weight in (("M5", 1.0), ("H1", 2.0), ("H4", 2.0)):
            trend = tf_ctx.get(tf, {}).get("trend")
            score = 1.0 if trend == "up" else (-1.0 if trend == "down" else 0.0)
            weighted += weight * score
            total += weight
        average = weighted / total if total else 0.0
        dot = max(-1.0, min(1.0, direction * average))
        return 0.5 + 0.5 * dot

    def _exit_position(self, ticket: int, reason: str) -> None:
        """Close a position and record the confidence-driven exit."""
        ok = self._broker.close_position(ticket)
        if ok:
            self._state.add_log(
                "info",
                "confidence exit: %s (ticket %s)" % (reason, ticket),
            )
            self._trade_confidence.pop(ticket, None)
        else:
            _LOG.warning("failed to close position %s (%s)", ticket, reason)
            conf = self._trade_confidence.get(ticket)
            if conf:
                conf["decision"] = "exit_failed"

    # ------------------------------------------------------------------
    # Trade journal (record every closed order for backtesting)
    # ------------------------------------------------------------------
    def _load_persisted_trades(self) -> None:
        """Load previously recorded closed trades from the JSONL journal."""
        try:
            with open(self._trade_log_path, "r", encoding="utf-8") as fh:
                records = [json.loads(line) for line in fh if line.strip()]
        except (OSError, ValueError):
            return
        if records:
            self._state.trade_history = records[-1000:]
            self._state.add_log(
                "info", "loaded %d historical trades from journal" % len(records)
            )

    def _backfill_history_from_mt5(self) -> None:
        """Populate the journal with recently closed broker trades (best-effort).

        Trades closed while the bot was running are captured live with full
        metadata; this fills in any that closed while it was offline, recovering
        the style from the deal comment (e.g. \"scalping_ranging\" -> scalping).
        """
        try:
            deals = self._broker.get_history(days=7)
        except Exception as exc:
            _LOG.warning("history backfill failed: %s", exc)
            return
        if not deals:
            return
        existing = {str(r.get("ticket")) for r in self._state.trade_history}
        by_pos: dict[str, list[dict[str, Any]]] = {}
        for d in deals:
            pid = str(d.get("position_id", "")).strip()
            if pid:
                by_pos.setdefault(pid, []).append(d)
        new_records: list[dict[str, Any]] = []
        for pid, ds in by_pos.items():
            if pid in existing:
                continue
            outs = [d for d in ds if int(d.get("entry", 0)) == 1]
            if not outs:
                continue  # still open
            ins = [d for d in ds if int(d.get("entry", 0)) == 0]
            out_deal = outs[-1]
            in_deal = ins[0] if ins else None
            profit = sum(float(d.get("profit", 0.0)) for d in ds)
            commission = sum(float(d.get("commission", 0.0)) for d in ds)
            swap = sum(float(d.get("swap", 0.0)) for d in ds)
            comment = str(in_deal.get("comment", "")) if in_deal else ""
            style = comment.split("_")[0] if ("_" in comment and comment) else (comment or None)
            if in_deal is not None:
                direction = "buy" if int(in_deal.get("type", 0)) == 0 else "sell"
            else:
                direction = None
            new_records.append(
                {
                    "ticket": int(pid) if pid.lstrip("-").isdigit() else pid,
                    "position_id": pid,
                    "symbol": out_deal.get("symbol")
                    or (in_deal.get("symbol") if in_deal else self._symbol),
                    "style": style,
                    "strategy": None,
                    "direction": direction,
                    "volume": float(out_deal.get("volume", 0.0)),
                    "entry_time": in_deal.get("time") if in_deal else None,
                    "entry_price": float(in_deal.get("price", 0.0)) if in_deal else None,
                    "planned_stop_loss": None,
                    "planned_take_profit": None,
                    "risk_amount": None,
                    "risk_percent": None,
                    "entry_confidence": None,
                    "exit_confidence": None,
                    "exit_time": out_deal.get("time"),
                    "exit_price": float(out_deal.get("price", 0.0)),
                    "profit": round(profit, 2),
                    "commission": round(commission, 2),
                    "swap": round(swap, 2),
                    "exit_reason": str(out_deal.get("comment", "")),
                    "duration_seconds": None,
                    "outcome": "win" if profit > 0 else ("loss" if profit < 0 else "flat"),
                    "backfilled": True,
                }
            )
        if not new_records:
            return
        self._state.trade_history.extend(new_records)
        self._state.trade_history = self._state.trade_history[-1000:]
        for record in new_records:
            self._persist_trade(record)
        self._state.add_log(
            "info",
            "backfilled %d closed trades from broker history" % len(new_records),
        )

    def _detect_closed_trades(self, broker_positions: list[dict[str, Any]]) -> None:
        """Record every tracked position that is no longer open."""
        open_tickets = {int(p.get("ticket", 0)) for p in broker_positions}
        for ticket in list(self._trade_confidence.keys()):
            if ticket in open_tickets:
                continue
            meta = self._trade_confidence.pop(ticket, None)
            if meta is not None:
                self._record_closed_trade(ticket, meta)

    def _record_closed_trade(self, ticket: int, meta: dict[str, Any]) -> None:
        """Build a complete trade record (entry + exit) and persist it."""
        try:
            deals = self._broker.get_position_deals(ticket)
        except Exception as exc:
            _LOG.warning("failed to fetch deals for %s: %s", ticket, exc)
            deals = []
        profit = sum(float(d.get("profit", 0.0)) for d in deals) if deals else 0.0
        commission = sum(float(d.get("commission", 0.0)) for d in deals) if deals else 0.0
        swap = sum(float(d.get("swap", 0.0)) for d in deals) if deals else 0.0
        exit_deal = None
        for d in deals:
            if int(d.get("entry", 0)) == 1:  # DEAL_ENTRY_OUT
                exit_deal = d
        exit_price = float(exit_deal.get("price", 0.0)) if exit_deal else None
        exit_ts = int(exit_deal.get("time", 0)) if exit_deal else 0
        exit_time = (
            datetime.fromtimestamp(exit_ts, tz=UTC).isoformat()
            if exit_ts
            else datetime.now(UTC).isoformat()
        )
        exit_reason = (
            str(exit_deal.get("comment", "")) if exit_deal else meta.get("decision", "closed")
        )
        entry_time = meta.get("entry_time")
        duration = None
        try:
            if entry_time and exit_ts:
                duration = int(exit_ts - datetime.fromisoformat(entry_time).timestamp())
        except (TypeError, ValueError):
            duration = None

        record = {
            "ticket": ticket,
            "position_id": ticket,
            "symbol": self._symbol,
            "style": meta.get("style"),
            "strategy": meta.get("strategy"),
            "direction": meta.get("direction"),
            "volume": meta.get("volume"),
            "entry_time": entry_time,
            "entry_price": meta.get("entry_price"),
            "planned_stop_loss": meta.get("stop_loss"),
            "planned_take_profit": meta.get("take_profit"),
            "risk_amount": meta.get("risk_amount"),
            "risk_percent": meta.get("risk_percent"),
            "entry_confidence": meta.get("entry_confidence"),
            "exit_confidence": meta.get("current_confidence"),
            "exit_time": exit_time,
            "exit_price": exit_price,
            "profit": round(profit, 2),
            "commission": round(commission, 2),
            "swap": round(swap, 2),
            "exit_reason": exit_reason,
            "duration_seconds": duration,
            "outcome": "win" if profit > 0 else ("loss" if profit < 0 else "flat"),
        }
        self._state.trade_history.append(record)
        self._state.trade_history = self._state.trade_history[-1000:]
        self._persist_trade(record)
        self._state.add_log(
            "info",
            "trade closed: ticket %s %s %s P/L %.2f (%s)"
            % (ticket, record.get("style"), record.get("direction"), profit, exit_reason),
        )

    def _persist_trade(self, record: dict[str, Any]) -> None:
        """Append one closed-trade record to the JSONL journal."""
        try:
            directory = os.path.dirname(self._trade_log_path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(self._trade_log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        except OSError as exc:
            _LOG.warning("failed to persist trade record: %s", exc)