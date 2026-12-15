"""TradingLoop - Continuous DEMO trading loop.

Wires MT5 market data → regime detection → strategy selection → risk
assessment → execution → position tracking → dashboard state.

Runs in a background daemon thread so it does not block the FastAPI server.
Live trading is disabled by design (ExecutionEngine rejects 'live' mode).
"""

from __future__ import annotations

import json
import logging
import math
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
from app.risk.adaptive import (
    AdaptiveStopPlanner,
    VolatilityRegime,
    atr_and_percentile,
    classify_volatility,
)
from app.strategies.counter_trend import CounterTrendStrategy
from app.analysis.market_structure_analyzer import MarketStructureAnalyzer
from app.analysis.price_action import PriceActionAnalyzer, PriceActionSnapshot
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
# Each bot is a single trade direction. Both analyse a shared multi-timeframe
# profile; the buy bot only opens longs and the sell bot only opens shorts.
_STYLE_TIMEFRAMES = {
    "buy": ["M5", "M15", "H1"],
    "sell": ["M5", "M15", "H1"],
}
# Per-bot trading style -> analysed timeframes (entry TF first). Scalping is
# intentionally not offered: every bot runs an intraday or swing profile.
_TRADING_STYLE_TIMEFRAMES = {
    "intraday": ["M5", "M15", "H1"],
    "swing": ["M15", "H1", "H4"],
}
# Deeper pullback (in ATR) and looser spread tolerance for the slower profile.
_TRADING_STYLE_PULLBACK = {"intraday": 0.30, "swing": 0.50}
_TRADING_STYLE_SPREAD = {"intraday": 0.75, "swing": 0.90}
_TRADING_STYLE_MAP = {
    "intraday": TradingStyle.INTRADAY,
    "swing": TradingStyle.SWING,
}
_BOT_DIRECTION = {"buy": TradeDirection.BUY, "sell": TradeDirection.SELL}
# Persisted placement times for resting limit orders, so the dashboard "Age"
# column keeps counting across engine restarts instead of resetting to 0.
_PENDING_TIMES_PATH = os.path.join("data", "pending_times.json")

# Per-bot confidence mechanisms: weights over the five confidence components
# (entry / trend / profit / prediction / price_action) plus the confidence-based
# exit thresholds. Each bot can pick its own; the loop self-tunes the choice over
# time from that bot's trade history.
_CONFIDENCE_MECHANISMS: dict[str, dict[str, float]] = {
    "balanced":  {"entry": 0.25, "trend": 0.25, "profit": 0.22, "prediction": 0.13, "price_action": 0.15,
                  "exit_low": 0.30, "tp_high": 0.80, "ema_alpha": 0.45,
                  "exit_confirmations": 2, "tp_confirmations": 2, "tp_min_r": 0.5,
                  "giveback_min_r": 0.8, "giveback_ratio": 0.5, "stale_seconds": 0},
    "trend":     {"entry": 0.12, "trend": 0.42, "profit": 0.18, "prediction": 0.13, "price_action": 0.15,
                  "exit_low": 0.31, "tp_high": 0.82, "ema_alpha": 0.40,
                  "exit_confirmations": 2, "tp_confirmations": 2, "tp_min_r": 0.6,
                  "giveback_min_r": 0.9, "giveback_ratio": 0.5, "stale_seconds": 0},
    "momentum":  {"entry": 0.17, "trend": 0.17, "profit": 0.34, "prediction": 0.17, "price_action": 0.15,
                  "exit_low": 0.30, "tp_high": 0.78, "ema_alpha": 0.50,
                  "exit_confirmations": 2, "tp_confirmations": 2, "tp_min_r": 0.4,
                  "giveback_min_r": 0.7, "giveback_ratio": 0.5, "stale_seconds": 0},
    "forecast":  {"entry": 0.17, "trend": 0.17, "profit": 0.13, "prediction": 0.38, "price_action": 0.15,
                  "exit_low": 0.28, "tp_high": 0.80, "ema_alpha": 0.40,
                  "exit_confirmations": 2, "tp_confirmations": 2, "tp_min_r": 0.5,
                  "giveback_min_r": 0.8, "giveback_ratio": 0.6, "stale_seconds": 0},
}
# Per-bot price-forecast mechanisms: weights over the EMA/RSI/MACD/momentum and
# structural price-action inputs, plus a directional threshold and an ATR move
# multiplier.
_FORECAST_MECHANISMS: dict[str, dict[str, float]] = {
    "balanced":  {"ema": 0.30, "rsi": 0.20, "macd": 0.16, "momentum": 0.16, "price_action": 0.18, "threshold": 0.15, "move_mult": 1.5},
    "trend":     {"ema": 0.40, "rsi": 0.12, "macd": 0.17, "momentum": 0.13, "price_action": 0.18, "threshold": 0.15, "move_mult": 1.3},
    "reversion": {"ema": 0.16, "rsi": 0.38, "macd": 0.12, "momentum": 0.16, "price_action": 0.18, "threshold": 0.12, "move_mult": 1.2},
    "attack":    {"ema": 0.25, "rsi": 0.16, "macd": 0.21, "momentum": 0.20, "price_action": 0.18, "threshold": 0.18, "move_mult": 1.8},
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
        # Multi-symbol universe (falls back to the primary symbol).
        self._symbols: list[str] = []
        self._ticks: dict[str, Any] = {}
        self._pending_by_symbol: dict[str, list[dict[str, Any]]] = {}

        self._data_provider = GoldDataProvider(symbol=self._symbol, timeframe=timeframe)
        self._registry = StrategyRegistry()
        self._selector = StrategySelector()
        # Structural price-action read shared by forecast / entries / confidence.
        self._price_action = PriceActionAnalyzer()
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
        # Latest short-horizon price forecast per open position (ticket -> forecast).
        self._trade_prediction: dict[int, dict[str, Any]] = {}
        # Per-bot, per-strategy performance weights learned from trade history.
        self._strategy_stats: dict[str, dict[str, dict[str, Any]]] = {}
        # Live tracking of placed limit orders (ticket -> placement metadata).
        self._pending_limits: dict[str, dict[str, Any]] = self._load_pending_times()
        # Counter-trend kill-switch: per-bot consecutive-loss streak + cooldown.
        self._counter_streak: dict[str, int] = {}
        self._counter_cooldown_until: dict[str, float] = {}
        # NOTE: the per-(symbol, bot) order delay is derived from the bot's
        # resting limit orders (see ``_entry_cooldown_remaining``), so there is no
        # separate timestamp to keep here.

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

        # Per-symbol ticks, markets and positions (aggregate across the universe).
        positions_out: list[dict[str, Any]] = []
        broker_positions_all: list[dict[str, Any]] = []
        markets: dict[str, dict[str, Any]] = {}
        self._ticks = {}
        for sym in self._symbols:
            self._symbol = sym
            try:
                tick = self._broker.get_tick(sym)
            except Exception:
                tick = None
            if tick is not None:
                self._ticks[sym] = tick
                markets[sym] = {
                    "symbol": sym,
                    "bid": tick.bid,
                    "ask": tick.ask,
                    "spread": round(tick.spread, 5),
                    "timestamp": tick.timestamp.isoformat(),
                    "session": "closed" if self._market_is_closed() else "open",
                }
            try:
                broker_positions = self._broker.get_positions(sym)
            except Exception:
                broker_positions = []
            # Aggregate across symbols; closed-trade detection runs once on the
            # full snapshot after the loop (per-symbol detection used to close
            # other symbols' trades every tick).
            broker_positions_all.extend(broker_positions)
            for p in broker_positions:
                entry = {
                    "ticket": str(p.get("ticket", "")),
                    "symbol": p.get("symbol", sym),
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
                    entry["mgmt_action"] = cf.get("mgmt_action")
                    entry["mgmt_reason"] = cf.get("mgmt_reason")
                    entry["exit_low"] = cf.get("exit_low")
                    entry["tp_high"] = cf.get("tp_high")
                    entry["r_multiple"] = cf.get("r_multiple")
                pred = self._trade_prediction.get(int(p.get("ticket", 0)))
                if pred is not None:
                    entry["forecast_direction"] = pred.get("direction", "flat")
                    entry["forecast_probability"] = float(pred.get("probability", 0.0))
                positions_out.append(entry)
        self._state.markets = markets
        self._state.market = markets.get(self._state.symbol) or (
            next(iter(markets.values())) if markets else {}
        )
        self._state.positions = positions_out
        # Reconcile tracked trades against the full multi-symbol snapshot once,
        # so a position open on another symbol is never mistaken for closed.
        self._detect_closed_trades(broker_positions_all)
        self._symbol = self._state.symbol

    def _compute_timeframe_context(self) -> dict[str, Any]:
        """Compute a simple multi-timeframe trend summary for self._symbol."""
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
            change_pct = ((last_close - ref_close) / ref_close * 100.0) if ref_close else 0.0
            context[tf] = {
                "close": round(last_close, 2),
                "trend": trend,
                "change_pct": round(change_pct, 3),
            }
        return context

    def _refresh_timeframe_contexts(self) -> None:
        """Compute the multi-timeframe summary for every symbol in the universe."""
        contexts: dict[str, dict[str, Any]] = {}
        primary = self._state.symbol
        for sym in self._symbols:
            self._symbol = sym
            try:
                contexts[sym] = self._compute_timeframe_context()
            except Exception:
                contexts[sym] = {}
        self._state.timeframe_contexts = contexts
        self._state.timeframe_context = contexts.get(primary, {})
        self._symbol = primary

    def _sync_universe(self) -> None:
        """Resolve the symbol universe (state.symbols) + the primary symbol.

        The bot trades every symbol in the list each tick. If the list is empty
        it falls back to the single ``state.symbol`` (backwards compatible).
        """
        raw = [str(s).strip() for s in (self._state.symbols or []) if str(s).strip()]
        primary = str(self._state.symbol or "").strip()
        if primary and primary not in raw:
            raw = [primary] + raw
        if not raw:
            raw = [primary or self._symbol]
        seen: set[str] = set()
        symbols: list[str] = []
        for s in raw:
            if s not in seen:
                seen.add(s)
                symbols.append(s)
        symbols = symbols[:10]  # keep the per-tick workload bounded
        self._symbols = symbols
        if not primary:
            primary = symbols[0]
            self._state.symbol = primary
        self._state.symbols = list(symbols)
        if primary != self._symbol:
            self._symbol = primary
            self._market_closed_until = 0.0
            self._data_provider = GoldDataProvider(symbol=primary, timeframe=self._timeframe)
            self._builder = OrderBuilder(
                symbol=primary, deviation_points=10, filling_mode=FillingMode.IOC
            )
            self._state.add_log("info", f"market changed to {primary}")
        else:
            self._symbol = primary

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
        """Single iteration of the trading loop (multi-symbol)."""
        self._sync_universe()
        self._sync_account()
        if not self._symbols:
            return
        self._refresh_state()               # ticks + markets + aggregated positions
        self._refresh_timeframe_contexts()  # per-symbol trend context
        primary = self._state.symbol or self._symbols[0]

        # Manage open positions / confidence / pending orders for every symbol.
        pending_all: list[dict[str, Any]] = []
        for sym in self._symbols:
            tick = self._ticks.get(sym)
            if tick is None:
                continue
            self._symbol = sym
            self._manage_positions(tick)
            self._monitor_confidence(tick)
            self._maintain_pending_orders(tick)
            pending_all.extend(self._pending_by_symbol.get(sym, []))
        self._state.pending_orders = pending_all

        # Evaluate the direction bots for every symbol (per-symbol order builder
        # + data provider so orders/specs target the correct instrument).
        for sym in self._symbols:
            tick = self._ticks.get(sym)
            if tick is None:
                continue
            self._symbol = sym
            self._builder = OrderBuilder(
                symbol=sym, deviation_points=10, filling_mode=FillingMode.IOC
            )
            self._data_provider = GoldDataProvider(symbol=sym, timeframe=self._timeframe)
            try:
                self._evaluate_bots(tick)
            except Exception as exc:
                _LOG.warning("bot eval failed on %s: %s", sym, exc)
                self._state.add_log("error", f"[{sym}] bot eval failed: {exc}")

        # Restore the primary symbol for the legacy single-symbol cards.
        self._symbol = primary
        self._builder = OrderBuilder(
            symbol=primary, deviation_points=10, filling_mode=FillingMode.IOC
        )
        self._data_provider = GoldDataProvider(symbol=primary, timeframe=self._timeframe)
        if self._state.market:
            self._state.market["session"] = (
                "closed" if self._market_is_closed() else "open"
            )

    def _evaluate_bots(self, tick: Any) -> None:
        """Evaluate every enabled direction bot on its trading-style timeframes.

        Each bot (buy / sell) runs the full signal -> risk -> execute pipeline on
        the timeframes of its ``trading_style`` profile (intraday or swing).
        Enabled bots are controlled by the per-bot flag in state.bots, and each
        bot reports its latest planning into state.bot_planning[symbol:style].
        """
        # Learn per-strategy weights from trade history before trading.
        self._strategy_stats = self._compute_strategy_stats()
        self._state.strategy_stats = self._strategy_stats
        # Self-tune each bot's confidence / forecast mechanism over time.
        self._optimize_mechanisms()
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
                    style, self._bot_timeframes(style), tick, spec, risk
                )
            except Exception as exc:
                _LOG.warning("style bot %s failed: %s", style, exc)
                err_plan = {
                    "style": style,
                    "symbol": self._symbol,
                    "decision": "error",
                    "intent": "[%s] error: %s" % (style, exc),
                }
                self._enrich_plan(style, err_plan)
                self._state.bot_planning[f"{self._symbol}:{style}"] = err_plan
                continue
            # Snapshot this bot's latest planning into its per-(symbol, style) slot.
            plan = dict(self._state.planning)
            plan["symbol"] = self._symbol
            self._enrich_plan(style, plan)
            self._state.bot_planning[f"{self._symbol}:{style}"] = plan
            self._state.strategy = {
                "style": style,
                "symbol": self._symbol,
                "regime": plan.get("regime", ""),
                "regime_confidence": plan.get("regime_confidence", 0.0),
                "selected_strategies": plan.get("selected_strategies", []),
            }

    def _count_positions_by_style(self, style: str) -> int:
        """Count open positions + pending orders for this bot's direction.

        Counting by *direction* (not by the order comment) is deliberate: the
        broker position/order comment can be empty, truncated or rewritten, so
        a comment-prefix match silently reads 0 and lets the bot stack duplicate
        orders past ``max_orders``. Each bot only ever trades one direction
        (``buy`` -> BUY, ``sell`` -> SELL), so counting every position and
        pending order of that direction for the active symbol is the robust
        way to enforce the limit.

        MT5 codes: position type 0=BUY, 1=SELL; pending order types are
        2=buy_limit, 3=sell_limit, 4=buy_stop, 5=sell_stop (even=buy, odd=sell).
        """
        want_buy = _BOT_DIRECTION.get(style) == TradeDirection.BUY
        try:
            positions = self._broker.get_positions(self._symbol)
        except Exception:
            positions = []
        count = 0
        for p in positions:
            try:
                pos_type = int(p.get("type", -1))
            except (TypeError, ValueError):
                continue
            if (pos_type == 0) == want_buy:
                count += 1
        try:
            orders = self._broker.get_pending_orders(self._symbol)
        except Exception:
            orders = []
        for o in orders:
            try:
                order_type = int(o.get("type", -1))
            except (TypeError, ValueError):
                continue
            if (order_type % 2 == 0) == want_buy:
                count += 1
        return count

    def _entry_cooldown_remaining(
        self, symbol: str, style: str, bot_cfg: dict[str, Any]
    ) -> float:
        """Seconds left before this bot may add another order on this symbol.

        The delay is scoped to a single (symbol, bot) pair and is measured from
        that bot's **resting limit order** on the symbol:

        * nothing resting (no limit order) -> 0, the bot is free to trade again;
        * a limit order is resting -> wait ``entry_cooldown_seconds`` after the
          newest one before adding another.

        Because the scope is per symbol (and per bot) a delay on one symbol never
        blocks the same bot on another symbol, and the sibling bot is always
        independent.
        """
        try:
            delay = float(bot_cfg.get("entry_cooldown_seconds", 30.0) or 0.0)
        except (TypeError, ValueError):
            delay = 0.0
        if delay <= 0:
            return 0.0
        newest = 0.0
        for meta in self._pending_limits.values():
            if meta.get("symbol") != symbol or meta.get("style") != style:
                continue
            try:
                placed = float(meta.get("placed_at") or 0.0)
            except (TypeError, ValueError):
                continue
            if placed > newest:
                newest = placed
        if newest <= 0:
            return 0.0
        remaining = delay - (time.time() - newest)
        return remaining if remaining > 0 else 0.0

    def _price_action_snapshot(
        self,
        candles: list[Candle],
        atr: float | None = None,
        enabled: bool = True,
    ) -> PriceActionSnapshot:
        """Price-action read for a candle series (empty snapshot if disabled)."""
        if not enabled or not candles:
            return PriceActionSnapshot()
        try:
            return self._price_action.analyze(candles, atr)
        except Exception as exc:
            _LOG.warning("price action analysis failed: %s", exc)
            return PriceActionSnapshot()

    def _apply_price_action(
        self,
        confidence: float,
        alignment: float,
        pa: PriceActionSnapshot,
        bot_cfg: dict[str, Any],
    ) -> tuple[float, str | None]:
        """Blend price action into signal confidence and gate hard conflicts.

        Agreement scales the raw confidence by 0.80x..1.20x; a high-confidence
        read that strongly opposes the trade blocks the entry outright.
        """
        base = max(0.0, min(1.0, float(confidence)))
        if not bool(bot_cfg.get("price_action_enabled", True)):
            return base, None
        effective = max(0.0, min(1.0, base * (0.80 + 0.40 * float(alignment))))
        if bool(bot_cfg.get("price_action_conflict_gate", True)):
            min_conf = float(bot_cfg.get("price_action_min_confidence", 0.55))
            max_align = float(bot_cfg.get("price_action_conflict_alignment", 0.25))
            if pa.confidence >= min_conf and alignment <= max_align:
                return effective, "pa_conflict"
        return effective, None

    def _enrich_plan(self, style: str, plan: dict[str, Any]) -> None:
        """Attach a human-readable 'thinking' trace, market state and what the
        bot is waiting for, so the dashboard can show the bot's reasoning for
        every outcome (including the many early-return paths)."""
        bot_cfg = self._state.bots.get(style, {})
        mode = str(bot_cfg.get("strategy_mode", "adaptive"))
        side = "BUY" if _BOT_DIRECTION.get(style) == TradeDirection.BUY else "SELL"
        decision = str(plan.get("decision", "") or "waiting_for_signal")
        intent = str(plan.get("intent", "") or "")
        market = (self._state.markets or {}).get(self._symbol) or self._state.market or {}
        tf_ctx = (self._state.timeframe_contexts or {}).get(self._symbol) or self._state.timeframe_context or {}

        ups = downs = 0
        for tf in ("M5", "H1", "H4"):
            t = (tf_ctx.get(tf) or {}).get("trend")
            if t == "up":
                ups += 1
            elif t == "down":
                downs += 1
        trend = "up" if ups > downs else ("down" if downs > ups else "mixed")

        signals = plan.get("signals") or {}
        best = plan.get("best_signal") or {}
        sel = plan.get("selected_strategies") or []
        regime = plan.get("regime")
        regime_conf = plan.get("regime_confidence")
        risk = plan.get("risk_assessment") or {}

        plan["mode"] = mode
        plan["side"] = side
        plan["trading_style"] = self._bot_trading_style(style)
        plan["market_state"] = {
            "price": market.get("bid"),
            "spread": market.get("spread"),
            "session": market.get("session"),
            "trend": trend,
            "regime": regime,
            "regime_confidence": regime_conf,
            "volatility_regime": best.get("volatility_regime"),
            "volatility_percentile": best.get("volatility_percentile"),
        }

        thinking: list[str] = []
        if market.get("bid") is not None:
            thinking.append(
                "Market: price %s, spread %s, session %s."
                % (market.get("bid"), market.get("spread"), market.get("session"))
            )
        if regime:
            thinking.append("Regime: %s (confidence %s)." % (regime, regime_conf))
        thinking.append("Multi-timeframe trend: %s." % trend)
        if sel:
            thinking.append("Strategies considered: %s." % ", ".join(sorted(sel)))
        if plan.get("fallback"):
            thinking.append(str(plan.get("fallback")))
        if best.get("strategy"):
            thinking.append(
                "Best signal: %s %s (confidence %s, R:R %s)."
                % (
                    best.get("strategy"),
                    str(best.get("direction", "")).upper(),
                    best.get("confidence"),
                    best.get("reward_risk"),
                )
            )
        pa = plan.get("price_action") or {}
        if pa:
            detail = " | ".join(
                str(x) for x in (pa.get("structure"), pa.get("pattern"), pa.get("location"))
                if x
            )
            thinking.append(
                "Price action: %s — bias %+.2f (conf %.2f, align %.2f)."
                % (
                    detail or "neutral",
                    float(pa.get("bias", 0.0) or 0.0),
                    float(pa.get("confidence", 0.0) or 0.0),
                    float(pa.get("alignment", 0.5) or 0.5),
                )
            )

        if decision == "market_closed":
            thinking.append("Market is closed; no orders can be placed now.")
            waiting = "Waiting for the trading session to open."
        elif decision == "counter_cooldown":
            thinking.append("Counter-trend mode is paused after consecutive losses.")
            waiting = "Cooling down; counter mode resumes automatically."
        elif decision == "style_limit":
            thinking.append("This bot is already at its position/order limit.")
            waiting = "Waiting for an open slot (a position/order to close) before the next entry."
        elif decision == "entry_cooldown":
            thinking.append("An order was just submitted for this symbol; entry is paused briefly to avoid duplicate orders.")
            waiting = "Cooling down after the last entry before considering another order."
        elif decision == "spread_too_wide":
            thinking.append("Spread is too wide relative to the stop distance.")
            waiting = "Waiting for the spread to narrow before entering."
        elif decision == "no_signal":
            if mode == "counter":
                hint = (
                    "an extreme stretch (RSI overbought/oversold + outside the Bollinger band) "
                    "with a reversal candle in a ranging/low-vol regime"
                )
            elif mode == "trend":
                hint = "a trend-aligned pullback or breakout entry"
            else:
                hint = "a valid setup from any enabled strategy"
            thinking.append("No %s signal matched all filters this bar." % side)
            waiting = "Waiting for %s." % hint
        elif decision == "risk_rejected":
            reason = risk.get("rejection_reason") or "risk checks failed"
            thinking.append("A setup was found but blocked by risk: %s." % reason)
            waiting = "Waiting for a setup that clears risk (better R:R / smaller spread)."
        elif decision == "executing":
            thinking.append("Risk approved; submitting the order.")
            waiting = "Executing now."
        elif decision == "filled":
            thinking.append("Order filled; now actively managing the position.")
            waiting = "Managing the open position (SL/TP, trailing, confidence)."
        elif decision == "limit_placed":
            thinking.append("A limit order is resting for a better fill.")
            waiting = "Waiting for price to pull back to the limit price."
        elif decision == "rejected":
            thinking.append("The broker rejected the order.")
            waiting = "Waiting for the next valid setup."
        elif decision == "low_confidence":
            thinking.append("The best signal's confidence is below the required floor.")
            waiting = "Waiting for a higher-confidence setup."
        elif decision == "no_confluence":
            thinking.append("Signal direction conflicts with the higher-timeframe trend.")
            waiting = "Waiting for a setup aligned with the higher-timeframe trend."
        elif decision == "pa_conflict":
            thinking.append("Price action strongly opposes this setup (structure/pattern conflict).")
            waiting = "Waiting for price action to align with the signal before entering."
        elif decision == "uncertain_regime":
            thinking.append("Market regime is indeterminate right now.")
            waiting = "Waiting for a clearer regime (trending or ranging)."
        elif decision == "error":
            thinking.append("Recovered from an evaluation error; will retry next tick.")
            waiting = "Retrying on the next loop."
        else:
            thinking.append("Evaluating the market for an opportunity.")
            waiting = intent or "Waiting for a setup."

        plan["thinking"] = thinking
        plan["waiting_for"] = waiting

    @staticmethod
    def _order_type_name(order_type: Any) -> str:
        """Map an MT5 order type int to a readable pending-order kind."""
        mapping = {2: "buy_limit", 3: "sell_limit", 4: "buy_stop", 5: "sell_stop"}
        try:
            return mapping.get(int(order_type), "pending")
        except (TypeError, ValueError):
            return "pending"

    @staticmethod
    def _counter_strategy_config(bot_cfg: dict[str, Any]) -> dict[str, Any]:
        """Build a CounterTrendStrategy config from a bot's tunable params."""
        return {
            "z_score_threshold": float(bot_cfg.get("counter_z_score", 2.0)),
            "rsi_oversold": float(bot_cfg.get("counter_rsi_oversold", 30.0)),
            "rsi_overbought": float(bot_cfg.get("counter_rsi_overbought", 70.0)),
            "adx_veto": float(bot_cfg.get("counter_adx_veto", 20.0)),
        }

    def _load_pending_times(self) -> dict[str, dict[str, Any]]:
        """Load persisted limit-order placement times (best-effort).

        Keeps the "Age" column meaningful across engine restarts; entries older
        than 7 days are dropped so the file cannot grow unbounded.
        """
        try:
            with open(_PENDING_TIMES_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        now = time.time()
        loaded: dict[str, dict[str, Any]] = {}
        for ticket, meta in data.items():
            if not isinstance(meta, dict):
                continue
            try:
                placed_at = float(meta.get("placed_at", now))
            except (TypeError, ValueError):
                continue
            if now - placed_at > 7 * 86400:
                continue
            loaded[str(ticket)] = {
                "placed_at": placed_at,
                "symbol": str(meta.get("symbol") or "") or None,
                "style": meta.get("style"),
                "strategy": meta.get("strategy"),
            }
        return loaded

    def _save_pending_times(self) -> None:
        """Persist limit-order placement times (best-effort)."""
        try:
            directory = os.path.dirname(_PENDING_TIMES_PATH)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(_PENDING_TIMES_PATH, "w", encoding="utf-8") as fh:
                json.dump(self._pending_limits, fh, indent=2)
        except OSError:
            pass

    def _maintain_pending_orders(self, tick: Any) -> None:
        """Track pending limit orders and auto-cancel stale (unfilled) ones.

        Reconciles the broker's live pending orders against the recorded
        placement time, computes each order's age and cancels orders that have
        been unfilled past their bot's ``limit_order_timeout_seconds`` (when
        ``limit_order_cancel_stale`` is enabled). The enriched snapshot is
        published to the dashboard via ``state.pending_orders``.
        """
        try:
            orders = self._broker.get_pending_orders(self._symbol)
        except Exception:
            orders = []
        now = time.time()
        changed = False
        live_tickets: set[str] = set()
        for o in orders:
            ticket = str(o.get("ticket", "")) if o.get("ticket") is not None else ""
            if not ticket:
                continue
            live_tickets.add(ticket)
            if ticket not in self._pending_limits:
                comment = str(o.get("comment", "") or "")
                order_style = comment.split("_")[0] if "_" in comment else "external"
                self._pending_limits[ticket] = {
                    "placed_at": now,
                    "symbol": self._symbol,
                    "style": order_style,
                }
                changed = True
        for ticket in list(self._pending_limits):
            meta = self._pending_limits.get(ticket) or {}
            owner = meta.get("symbol")
            # Only reconcile tickets owned by the symbol being processed. Other
            # symbols' orders are tracked by their own pass; pruning them here
            # used to reset every order's age to 0 on each multi-symbol tick.
            if owner is not None and owner != self._symbol:
                if owner not in self._symbols:
                    self._pending_limits.pop(ticket, None)
                    changed = True
                continue
            if ticket not in live_tickets:
                self._pending_limits.pop(ticket, None)
                changed = True

        snapshot: list[dict[str, Any]] = []
        for o in orders:
            ticket = str(o.get("ticket", "")) if o.get("ticket") is not None else ""
            if not ticket:
                continue
            meta = self._pending_limits.get(ticket) or {}
            placed_at = float(meta.get("placed_at", now))
            age = max(0.0, now - placed_at)
            comment = str(o.get("comment", "") or "")
            style = comment.split("_")[0] if "_" in comment else "external"
            cfg = self._state.bots.get(style, {})
            timeout = float(cfg.get("limit_order_timeout_seconds", 900))
            cancel_stale = bool(cfg.get("limit_order_cancel_stale", True))
            expired = timeout > 0 and age >= timeout
            if expired and cancel_stale and style in self._state.bots:
                self._broker.cancel_order(ticket)
                self._pending_limits.pop(ticket, None)
                changed = True
                self._state.add_log(
                    "info",
                    f"cancelled stale {style} limit order {ticket} "
                    f"(unfilled {int(age)}s > {int(timeout)}s)",
                )
                continue
            snapshot.append({
                "ticket": ticket,
                "symbol": o.get("symbol") or self._symbol,
                "type": self._order_type_name(o.get("type")),
                "volume": float(o.get("volume_current") or o.get("volume_initial") or 0.0),
                "price": float(o.get("price_open", 0.0) or 0.0),
                "sl": float(o.get("sl", 0.0)) if o.get("sl") else None,
                "tp": float(o.get("tp", 0.0)) if o.get("tp") else None,
                "comment": comment,
                "style": style,
                "placed_at": datetime.fromtimestamp(placed_at, tz=UTC).isoformat(),
                "age_seconds": int(age),
                "expired": expired,
                "timeout_seconds": int(timeout),
                "auto_cancel": cancel_stale,
            })
        self._pending_by_symbol[self._symbol] = snapshot
        if changed:
            self._save_pending_times()

    def modify_pending_order(
        self,
        ticket: str | int,
        *,
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        volume: float | None = None,
    ) -> bool:
        """Modify a pending order's price / SL / TP / volume."""
        ok = self._broker.modify_order(
            ticket, price=price, stop_loss=stop_loss,
            take_profit=take_profit, volume=volume,
        )
        if ok:
            self._state.add_log("info", f"modified pending order {ticket}")
        else:
            self._state.add_log("error", f"failed to modify pending order {ticket}")
        return ok

    def cancel_pending_order(self, ticket: str | int) -> bool:
        """Cancel a pending order by ticket."""
        ok = self._broker.cancel_order(ticket)
        self._pending_limits.pop(str(ticket), None)
        self._save_pending_times()
        if ok:
            self._state.add_log("info", f"cancelled pending order {ticket}")
        else:
            self._state.add_log("error", f"failed to cancel pending order {ticket}")
        return ok

    def _market_is_closed(self) -> bool:
        """True while the broker last reported the market closed (with backoff)."""
        return time.time() < self._market_closed_until

    def _position_style(self, pos: dict[str, Any]) -> str:
        """Resolve which direction bot a position belongs to.

        Prefers the order-comment tag (e.g. "buy_trending_up"); falls back to
        the position direction so externally-opened trades are still managed.
        """
        comment = str(pos.get("comment", "")).lower()
        for style in _STYLE_TIMEFRAMES:
            if comment.startswith(style):
                return style
        try:
            ptype = int(pos.get("type", 0))
        except (TypeError, ValueError):
            ptype = 0
        return "buy" if ptype == 0 else "sell"

    def _bot_trading_style(self, style: str) -> str:
        """Return a bot's trading-style profile: 'intraday' or 'swing'."""
        try:
            cfg = self._state.bots.get(style, {})
        except Exception:
            cfg = {}
        name = str(cfg.get("trading_style", "intraday") or "intraday").lower()
        return name if name in _TRADING_STYLE_TIMEFRAMES else "intraday"

    def _bot_timeframes(self, style: str) -> list[str]:
        """Timeframes analysed by this bot's profile (entry timeframe first)."""
        return list(_TRADING_STYLE_TIMEFRAMES[self._bot_trading_style(style)])

    @staticmethod
    def _signal_direction(sig: dict[str, Any]) -> TradeDirection | None:
        """Normalise a signal's direction to a TradeDirection (or None)."""
        value = sig.get("direction")
        if isinstance(value, TradeDirection):
            return value
        try:
            return TradeDirection(str(value))
        except Exception:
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
        """Fetch the latest candles for a bot's entry timeframe (MT5)."""
        timeframes = self._bot_timeframes(style)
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
        SELL). Limit orders wait for a volatility-based pullback — shallower for
        intraday, deeper for swing — never closer than the configured offset.
        """
        digits = int(getattr(spec, "digits", 2) or 2)
        point = float(getattr(spec, "point", 0.01) or 0.01)
        bid = float(tick.bid)
        ask = float(tick.ask)

        if not limit_orders:
            price = ask if direction == TradeDirection.BUY else bid
            return round(price, digits)

        pullback_factor = _TRADING_STYLE_PULLBACK.get(
            self._bot_trading_style(style), 0.30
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

    def _predict_price_adjustment(
        self,
        candles: list[Candle],
        atr: float,
        mechanism: str | None = None,
        use_price_action: bool = True,
    ) -> dict[str, Any]:
        """Forecast the likely next short-horizon price move.

        Blends EMA slope, RSI, MACD histogram, recent momentum and a structural
        **price-action** vote into a directional score in [-1, 1] with a
        probability and expected move size (price units). Positive = expected up,
        negative = expected down. The component weights, threshold and move
        multiplier come from the bot's configured forecast *mechanism*, so each
        bot can weight the inputs differently and the selection self-tunes.
        """
        mech_name = mechanism if mechanism in _FORECAST_MECHANISMS else "balanced"
        mech = _FORECAST_MECHANISMS[mech_name]
        pa = self._price_action_snapshot(candles, atr, enabled=use_price_action)
        flat = {
            "direction": "flat", "score": 0.0, "probability": 0.0,
            "predicted_move": 0.0, "mechanism": mech_name,
            "price_action": pa.as_dict(),
        }
        lookback = min(len(candles), 50)
        if lookback < 20 or atr <= 0:
            return flat
        closes = np.array([c.close for c in candles[-lookback:]], dtype=float)
        try:
            ema_fast = float(IndicatorEngine.ema_array(closes, 5)[-1])
            ema_slow = float(IndicatorEngine.ema_array(closes, 13)[-1])
            rsi, _, _ = IndicatorEngine.rsi(closes, 14)
            _, _, hist = IndicatorEngine.macd(closes, 12, 26, 9)
            hist_last = float(hist[-1]) if np.isfinite(hist[-1]) else 0.0
            recent = float(closes[-1] - closes[-4])
        except Exception:
            return flat

        def _clamp(x: float) -> float:
            return max(-1.0, min(1.0, x))

        w_ema = mech["ema"]
        w_rsi = mech["rsi"]
        w_macd = mech["macd"]
        w_mom = mech["momentum"]
        w_pa = float(mech.get("price_action", 0.0))
        wsum = (w_ema + w_rsi + w_macd + w_mom) or 1.0
        score = (
            w_ema * _clamp((ema_fast - ema_slow) / (atr * 0.5 + 1e-9))
            + w_rsi * _clamp((rsi - 50.0) / 25.0)
            + w_macd * _clamp(hist_last / (atr + 1e-9))
            + w_mom * _clamp(recent / (atr + 1e-9))
        ) / wsum

        # Structural price action votes with its own weight, scaled by how
        # confident the read is (neutral read contributes nothing).
        pa_vote = float(pa.bias) * float(pa.confidence)
        if w_pa > 0 and pa_vote:
            score = (score * wsum + w_pa * pa_vote) / (wsum + w_pa)
        score = _clamp(score)
        threshold = mech["threshold"]
        if score > threshold:
            direction = "up"
        elif score < -threshold:
            direction = "down"
        else:
            direction = "flat"
        return {
            "direction": direction,
            "score": round(score, 4),
            "probability": round(min(1.0, abs(score)), 4),
            "predicted_move": round(score * atr * mech["move_mult"], 5),
            "mechanism": mech_name,
            "price_action": pa.as_dict(),
        }

    def _compute_strategy_stats(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Derive per-bot, per-strategy performance from the trade journal.

        Win-rate and profit-factor are blended into a bounded weight (0..1) and
        shrunk toward neutral (0.5) for small samples, so the bot favours
        strategies that have historically worked for it without over-fitting a
        handful of trades.
        """
        stats: dict[str, dict[str, dict[str, Any]]] = {}
        for record in self._state.trade_history:
            bot = record.get("style")
            if bot not in self._state.bots:
                # Migrate legacy style tags to the direction bot that owns them.
                direction = str(record.get("direction", "")).lower()
                bot = direction if direction in ("buy", "sell") else None
            strategy = record.get("strategy")
            if not bot or not strategy:
                continue
            profit = float(record.get("profit", 0.0) or 0.0)
            entry = stats.setdefault(bot, {}).setdefault(
                strategy,
                {"trades": 0, "wins": 0, "losses": 0,
                 "gross_profit": 0.0, "gross_loss": 0.0, "net": 0.0},
            )
            entry["trades"] += 1
            entry["net"] += profit
            if profit > 0:
                entry["wins"] += 1
                entry["gross_profit"] += profit
            else:
                entry["losses"] += 1
                entry["gross_loss"] += abs(profit)
        min_trades = 3.0
        for strats in stats.values():
            for entry in strats.values():
                n = entry["trades"]
                win_rate = entry["wins"] / n if n else 0.5
                if entry["gross_loss"] > 0:
                    profit_factor = entry["gross_profit"] / entry["gross_loss"]
                else:
                    profit_factor = 2.0 if entry["gross_profit"] > 0 else 1.0
                pf_norm = profit_factor / (profit_factor + 1.0)
                raw = 0.6 * win_rate + 0.4 * pf_norm
                weight = (n * raw + min_trades * 0.5) / (n + min_trades)
                entry["win_rate"] = round(win_rate, 3)
                entry["profit_factor"] = round(profit_factor, 2)
                entry["expectancy"] = round(entry["net"] / n if n else 0.0, 4)
                entry["weight"] = round(max(0.0, min(1.0, weight)), 3)
        return stats

    def _compute_mechanism_perf(self) -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
        """Per bot, per mechanism-kind, per mechanism realised performance.

        Walks the trade journal and groups each closed trade by the confidence
        and forecast mechanisms that were active while it was managed, giving
        each bot its own win-rate / expectancy read-out per mechanism.
        """
        perf: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        for record in self._state.trade_history:
            bot = record.get("style")
            if bot not in self._state.bots:
                direction = str(record.get("direction", "")).lower()
                bot = direction if direction in ("buy", "sell") else None
            if not bot:
                continue
            profit = float(record.get("profit", 0.0) or 0.0)
            for kind, field, defs in (
                ("confidence", "confidence_mechanism", _CONFIDENCE_MECHANISMS),
                ("forecast", "forecast_mechanism", _FORECAST_MECHANISMS),
            ):
                name = record.get(field)
                if name not in defs:
                    continue
                arm = perf.setdefault(bot, {}).setdefault(kind, {}).setdefault(
                    name, {"trades": 0, "wins": 0, "net": 0.0}
                )
                arm["trades"] += 1
                arm["net"] += profit
                if profit > 0:
                    arm["wins"] += 1
        for kinds in perf.values():
            for arms in kinds.values():
                for arm in arms.values():
                    n = arm["trades"]
                    arm["win_rate"] = round(arm["wins"] / n, 3) if n else 0.0
                    arm["expectancy"] = round(arm["net"] / n, 4) if n else 0.0
        return perf

    def _optimize_mechanisms(self) -> None:
        """Self-tune each bot's confidence / forecast mechanism over time.

        Explore-then-exploit bandit: while any mechanism has fewer than a
        handful of realised trades it is tried next (so every option gathers
        evidence); once all are sampled the bot switches to the mechanism with
        the best expectancy for that bot, but only when the improvement clears a
        hysteresis margin to avoid thrashing on noise.
        """
        perf = self._compute_mechanism_perf()
        self._state.mechanism_perf = perf
        min_trials = 4
        changed = False
        for bot, cfg in self._state.bots.items():
            if not bool(cfg.get("auto_optimize_mechanisms", True)):
                continue
            for kind, key, defs in (
                ("confidence", "confidence_mechanism", _CONFIDENCE_MECHANISMS),
                ("forecast", "forecast_mechanism", _FORECAST_MECHANISMS),
            ):
                arms = perf.get(bot, {}).get(kind, {})
                names = list(defs)
                current = cfg.get(key)
                if current not in defs:
                    current = "balanced"
                under = [n for n in names if arms.get(n, {}).get("trades", 0) < min_trials]
                if under:
                    # Explore: try the least-sampled mechanism next.
                    pick = min(names, key=lambda n: arms.get(n, {}).get("trades", 0))
                else:
                    # Exploit: best expectancy, with a hysteresis margin.
                    best = max(names, key=lambda n: arms.get(n, {}).get("expectancy", 0.0))
                    if best != current:
                        cur_exp = arms.get(current, {}).get("expectancy", 0.0)
                        best_exp = arms.get(best, {}).get("expectancy", 0.0)
                        margin = max(0.02, 0.15 * abs(cur_exp))
                        pick = best if best_exp > cur_exp + margin else current
                    else:
                        pick = current
                if cfg.get(key) != pick:
                    cfg[key] = pick
                    changed = True
                    self._state.add_log(
                        "info",
                        "%s bot auto-selected %s mechanism: %s" % (bot, kind, pick),
                    )
        if changed:
            self._state.save_settings()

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
        only_direction = _BOT_DIRECTION.get(style)
        mode = str(bot_cfg.get("strategy_mode", "adaptive"))
        if mode == "counter":
            cooldown_until = self._counter_cooldown_until.get(style, 0.0)
            if time.time() < cooldown_until:
                remaining = int(cooldown_until - time.time())
                self._state.planning = {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "style": style,
                    "decision": "counter_cooldown",
                    "intent": f"[{style}] counter-trend cooling down ({remaining}s remaining)",
                }
                return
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
        remaining = self._entry_cooldown_remaining(self._symbol, style, bot_cfg)
        if remaining > 0:
            self._state.planning = {
                "timestamp": datetime.now(UTC).isoformat(),
                "style": style,
                "decision": "entry_cooldown",
                "intent": (
                    f"[{style}] order delay active ({remaining:.0f}s left after the "
                    "resting limit order) — waiting before adding another on this symbol."
                ),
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

        # Structural price action is computed once per evaluation (cheap) so it
        # is available to the entry filter *and* visible on the dashboard even
        # when no strategy produces a signal.
        atr_value = self._compute_atr(candles) or (float(candles[-1].close) * 0.005)
        pa_enabled = bool(bot_cfg.get("price_action_enabled", True))
        pa = self._price_action_snapshot(candles, atr_value, enabled=pa_enabled)
        self._state.planning["price_action"] = {**pa.as_dict(), "alignment": None}

        # Guard: avoid trading an indeterminate market (unless explicitly counter).
        skip_uncertain = bool(bot_cfg.get("skip_uncertain_regime", True))
        regime_val = str(getattr(regime, "value", regime)).lower()
        if skip_uncertain and regime_val == "uncertain" and mode != "counter":
            self._state.planning["decision"] = "uncertain_regime"
            self._state.planning["intent"] = (
                f"[{style}] regime uncertain — waiting for a clearer market"
            )
            return

        enabled_all = set(self._registry.get_enabled().keys())
        enabled = enabled_all
        if mode == "counter":
            enabled = enabled.intersection({"CounterTrendStrategy"})
        elif mode == "trend":
            enabled = enabled.intersection(
                {"TrendFollowingStrategy", "MomentumStrategy", "BreakoutStrategy"}
            )
        trading_style = _TRADING_STYLE_MAP.get(
            self._bot_trading_style(style), TradingStyle.ADAPTIVE
        )
        selected = self._selector.select_strategies(
            regime=regime,
            trading_style=trading_style,
            available_strategies=enabled,
            all_strategies=self._registry.get_all(),
        )
        # Counter mode in a non-ranging regime would otherwise select nothing and
        # sit idle for as long as the trend lasts. Fall back to the adaptive
        # suite so the bot can still trade; it keeps using counter setups
        # whenever the regime actually allows them.
        if mode == "counter" and not selected and bool(
            bot_cfg.get("counter_fallback_adaptive", True)
        ):
            selected = self._selector.select_strategies(
                regime=regime,
                trading_style=trading_style,
                available_strategies=enabled_all,
                all_strategies=self._registry.get_all(),
            )
            if selected:
                self._state.planning["fallback"] = (
                    "counter mode: no counter setups in %s regime — using adaptive "
                    "strategies" % regime_val
                )
        self._state.planning["selected_strategies"] = sorted(selected)
        self._state.planning["intent"] = f"[{style}] evaluating {len(selected)} strategies..."

        latest_candle = candles[-1]
        signals: dict[str, dict[str, Any]] = {}
        counter_cfg = self._counter_strategy_config(bot_cfg)
        for name in selected:
            strategy = self._registry.get(name)
            if name == "CounterTrendStrategy":
                # Per-bot configured instance so counter params are tunable.
                strategy = CounterTrendStrategy(config=counter_cfg)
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

        # Direction-only bot: keep only signals matching this bot's side.
        if only_direction is not None:
            signals = {
                n: s
                for n, s in signals.items()
                if self._signal_direction(s) == only_direction
            }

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
            side = "BUY" if only_direction == TradeDirection.BUY else "SELL"
            self._state.planning["decision"] = "no_signal"
            self._state.planning["intent"] = (
                f"[{style}] no {side} signal. Waiting for a setup."
            )
            return

        bot_stats = self._strategy_stats.get(style, {})

        def _weighted_score(item: tuple[str, dict[str, Any]]) -> float:
            name, sig = item
            weight = float(bot_stats.get(name, {}).get("weight", 0.5))
            return float(sig.get("confidence", 0.0)) * (0.75 + 0.5 * weight)

        best_name, best_sig = max(signals.items(), key=_weighted_score)
        best_weight = float(bot_stats.get(best_name, {}).get("weight", 0.5))
        direction_raw = best_sig["direction"]
        direction = (
            direction_raw
            if isinstance(direction_raw, TradeDirection)
            else TradeDirection(direction_raw)
        )
        signal_price = float(best_sig["price"])
        confidence = float(best_sig.get("confidence", 0.0))
        digits = int(getattr(spec, "digits", 2) or 2)

        # --- Price action: structural read for this setup -------------------
        dir_sign = 1 if direction == TradeDirection.BUY else -1
        pa_alignment = pa.alignment(dir_sign)
        effective_conf, pa_block = self._apply_price_action(
            confidence, pa_alignment, pa, bot_cfg
        )
        self._state.planning["price_action"] = {
            **pa.as_dict(),
            "alignment": round(pa_alignment, 4),
            "raw_confidence": round(confidence, 4),
            "effective_confidence": round(effective_conf, 4),
        }

        # --- Signal-quality gates (accuracy upgrade) ---
        # Record the candidate so the dashboard can show why we did/didn't act.
        self._state.planning["best_signal"] = {
            "strategy": best_name,
            "direction": str(direction),
            "confidence": round(effective_conf, 3),
            "raw_confidence": round(confidence, 3),
        }
        if pa_block:
            self._state.planning["decision"] = pa_block
            self._state.planning["intent"] = (
                f"[{style}] {str(direction).upper()} blocked by price action "
                f"({pa.structure}, bias {pa.bias:+.2f}, align {pa_alignment:.2f}) — skipped"
            )
            return
        confidence = effective_conf

        min_conf = float(bot_cfg.get("min_confidence", 0.5))
        if confidence < min_conf:
            self._state.planning["decision"] = "low_confidence"
            self._state.planning["intent"] = (
                f"[{style}] best {best_name} conf {confidence:.2f} "
                f"(price-action adj, raw {float(best_sig.get('confidence', 0.0)):.2f}) "
                f"< {min_conf:.2f} — skipped"
            )
            return
        if mode != "counter":
            min_align = float(bot_cfg.get("min_trend_alignment", 0.55))
            tf_ctx = (
                (self._state.timeframe_contexts or {}).get(self._symbol)
                or self._state.timeframe_context
                or {}
            )
            align = self._trend_alignment(tf_ctx, dir_sign)
            if align < min_align:
                self._state.planning["decision"] = "no_confluence"
                self._state.planning["intent"] = (
                    f"[{style}] {str(direction).upper()} vs higher-TF trend "
                    f"(align {align:.2f} < {min_align:.2f}) — skipped"
                )
                return

        # Conflicting price action -> demand a deeper pullback on limit entries.
        if limit_orders and pa_alignment < 0.45:
            limit_offset *= 1.0 + (0.45 - pa_alignment)

        # Calculate the best price to place the order:
        #  - market orders use the correct side of the book (ask for BUY / bid for SELL)
        #  - limit orders wait for a volatility-based pullback for a better fill
        entry_price = self._calculate_best_entry(
            direction, tick, atr_value, spec, limit_orders, limit_offset, style
        )

        # Adaptive SL/TP: structural levels + ATR-percentile volatility regime.
        # Placement uses swing highs/lows, support/resistance and a configurable
        # reward:risk ratio; distance scales with the volatility regime. Position
        # sizing later derives volume ONLY from the stop distance (never the TP).
        rp = self._state.risk_params or {}
        planner = AdaptiveStopPlanner(
            low_multiplier=float(rp.get("low_vol_mult", 0.75)),
            high_multiplier=float(rp.get("high_vol_mult", 1.35)),
            default_reward_risk=float(rp.get("reward_risk_ratio", 1.5)),
        )
        stop_plan = planner.plan(direction, entry_price, candles, atr_value, digits=digits)
        if stop_plan is None:
            stop_loss, take_profit = self._compute_best_stops(
                direction, entry_price, candles, atr_value, digits
            )
            stop_loss = round(float(stop_loss), digits)
            take_profit = round(float(take_profit), digits)
            vol_regime = VolatilityRegime.NORMAL.value
            vol_pct = 0.5
            sl_basis = tp_basis = "structural"
        else:
            stop_loss = stop_plan.stop_loss
            take_profit = stop_plan.take_profit
            vol_regime = stop_plan.regime.value
            vol_pct = stop_plan.volatility_percentile
            sl_basis = stop_plan.sl_basis
            tp_basis = stop_plan.tp_basis

        # Spread filter: skip signals whose broker spread is too large relative
        # to the intended stop distance (tighter tolerance intraday).
        stop_distance = abs(entry_price - stop_loss)
        max_spread_ratio = _TRADING_STYLE_SPREAD.get(
            self._bot_trading_style(style), 0.75
        )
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
            "weight": round(best_weight, 3),
            "reward_risk": round(abs(take_profit - entry_price) / stop_distance, 3) if stop_distance > 0 else 0.0,
            "volatility_regime": vol_regime,
            "volatility_percentile": round(vol_pct, 3),
            "sl_basis": sl_basis,
            "tp_basis": tp_basis,
        }
        self._state.planning["intent"] = (
            f"[{style}] {best_name}: {str(direction).upper()} @ {entry_price} "
            f"(conf {confidence:.2f}). Running risk checks..."
        )

        account = self._broker.get_account_info()
        equity = float(account.get("equity", 0.0))
        free_margin = float(account.get("margin_free", equity))
        spread_points = round(tick.spread / spec.point) if spec.point > 0 else 0.0
        session = self._data_provider.classify_session()
        rp = self._state.risk_params or {}
        slippage_price = float(rp.get("slippage_points", 1.0)) * float(spec.point)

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
            atr=atr_value,
            now=datetime.now(UTC),
            existing_positions=self._broker.get_positions(self._symbol),
            free_margin=free_margin,
            risk_per_trade_pct=float(rp.get("risk_per_trade_pct", 0.25)),
            slippage_price=slippage_price,
            spread_price=float(tick.spread),
            commission_per_lot=float(rp.get("commission_per_lot", 7.0)),
            min_reward_risk=float(rp.get("reward_risk_ratio", 1.5)),
            strategy_name=best_name,
        )
        self._state.risk = {
            "approved": decision.approved,
            "approved_volume": decision.approved_volume,
            "risk_amount": decision.risk_amount,
            "risk_percent": round(decision.risk_percent, 4),
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "risk_distance": stop_distance,
            "volatility_regime": vol_regime,
            "volatility_percentile": round(vol_pct, 3),
            "reward_risk": round(abs(take_profit - entry_price) / stop_distance, 3) if stop_distance > 0 else 0.0,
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
        # Resting limit orders themselves drive the per-(symbol, bot) order
        # delay; market orders leave no pending order, so their delay is 0.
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
                "symbol": self._symbol,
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
                "confidence_mechanism": str(bot_cfg.get("confidence_mechanism", "balanced")),
                "forecast_mechanism": str(bot_cfg.get("forecast_mechanism", "balanced")),
                "strategy_mode": mode,
            }
            self._state.planning["decision"] = "filled"
            self._state.planning["intent"] = (
                f"[{style}] ORDER FILLED: {result.filled_volume} {self._symbol} "
                f"@ {result.avg_price} (ticket {result.broker_ticket})"
            )
        elif str(result.status) == "open":
            if result.broker_ticket:
                self._pending_limits[str(result.broker_ticket)] = {
                    "placed_at": time.time(),
                    "symbol": self._symbol,
                    "style": style,
                    "strategy": best_name,
                }
                self._save_pending_times()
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
                self._smart_manage_position(pos, tick, spec, candle_cache)
            except Exception as exc:
                _LOG.warning("position mgmt error: %s", exc)

    def _seed_trade_confidence(self, pos: dict[str, Any]) -> dict[str, Any]:
        """Return the tracking record for a position, seeding untracked ones.

        Positions restored at startup, opened externally, or adopted after a
        restart have no in-memory record. Seed one from the live broker data so
        the Confidence / Forecast / Manage columns (and confidence-based exits)
        work for them too.
        """
        try:
            ticket = int(pos.get("ticket", 0))
        except (TypeError, ValueError):
            return {}
        if ticket == 0:
            return {}
        conf = self._trade_confidence.get(ticket)
        if conf is not None:
            return conf
        ptype = int(pos.get("type", 0) or 0)
        style_seed = self._position_style(pos)
        cfg_seed = self._state.bots.get(style_seed, {})
        entry_ts = pos.get("time")
        try:
            entry_time = (
                datetime.fromtimestamp(int(entry_ts), tz=UTC).isoformat()
                if entry_ts
                else datetime.now(UTC).isoformat()
            )
        except (TypeError, ValueError):
            entry_time = datetime.now(UTC).isoformat()
        price_open = float(pos.get("price_open", 0.0) or 0.0)
        pos_volume = float(pos.get("volume", 0.0) or 0.0)
        conf = {
            "symbol": pos.get("symbol") or self._symbol,
            "style": style_seed,
            "strategy": None,
            "direction": "buy" if ptype == 0 else "sell",
            "entry_time": entry_time,
            "entry_price": price_open if price_open > 0 else None,
            "volume": pos_volume if pos_volume > 0 else None,
            "stop_loss": float(pos.get("sl", 0.0)) if pos.get("sl") else None,
            "take_profit": float(pos.get("tp", 0.0)) if pos.get("tp") else None,
            "risk_amount": None,
            "risk_percent": None,
            "entry_confidence": 0.5,
            "current_confidence": 0.5,
            "decision": "holding",
            "confidence_mechanism": str(cfg_seed.get("confidence_mechanism", "balanced")),
            "forecast_mechanism": str(cfg_seed.get("forecast_mechanism", "balanced")),
            "strategy_mode": str(cfg_seed.get("strategy_mode", "adaptive")),
        }
        self._trade_confidence[ticket] = conf
        return conf

    def _smart_manage_position(
        self,
        pos: dict[str, Any],
        tick: Any,
        spec: Any = None,
        candle_cache: dict[str, list[Candle]] | None = None,
    ) -> None:
        """Analyze the market state and choose the best SL/TP adjustment for an
        open position: hold / breakeven / trail / lock profit / extend target."""
        try:
            ticket = int(pos.get("ticket", 0))
        except (TypeError, ValueError):
            return
        if ticket == 0:
            return
        style = self._position_style(pos)
        cfg = self._state.bots.get(style, {}) if style else {}
        management_enabled = bool(cfg.get("trade_management_enabled", True))
        digits = int(getattr(spec, "digits", 2) or 2) if spec is not None else 2
        point = float(getattr(spec, "point", 0.01) or 0.01) if spec is not None else 0.01
        ptype = int(pos.get("type", 0))
        direction = TradeDirection.BUY if ptype == 0 else TradeDirection.SELL
        entry = float(pos.get("price_open", 0.0))
        if entry <= 0:
            return
        current_sl = pos.get("sl")
        current_tp = pos.get("tp")

        style_key = style or "intraday"
        cache = candle_cache if candle_cache is not None else {}
        candles = cache.get(style_key)
        if candles is None:
            candles = self._get_style_candles(style_key)
            cache[style_key] = candles
        atr = self._compute_atr(candles) or 0.0

        if ptype == 0:
            profit_price = float(tick.bid) - entry
            current_price = float(tick.bid)
        else:
            profit_price = entry - float(tick.ask)
            current_price = float(tick.ask)
        dir_sign = 1 if ptype == 0 else -1
        cur_sl = float(current_sl) if current_sl else None
        cur_tp = float(current_tp) if current_tp else None
        conf = self._seed_trade_confidence(pos)
        tf_ctx = (
            (self._state.timeframe_contexts or {}).get(self._symbol)
            or self._state.timeframe_context
            or {}
        )

        # Volatility regime governs trail/lock widths.
        vol_mult = 1.0
        vol_regime = "normal"
        if candles and atr > 0:
            pct = atr_and_percentile(
                [c.high for c in candles], [c.low for c in candles], [c.close for c in candles]
            )
            if pct is not None:
                snap = classify_volatility(pct[1])
                vol_regime = str(snap.regime.value)
                vol_mult = float(snap.stop_multiplier)

        init_sl = conf.get("stop_loss") if conf.get("stop_loss") else current_sl
        try:
            risk0 = abs(entry - float(init_sl)) if init_sl else 0.0
        except (TypeError, ValueError):
            risk0 = 0.0
        r_multiple = (profit_price / risk0) if risk0 > 0 else 0.0

        trend_align = self._trend_alignment(tf_ctx, dir_sign)
        cur_conf = float(conf.get("current_confidence", 0.5))

        forecast_mech = str(cfg.get("forecast_mechanism", "balanced"))
        prediction = (
            self._predict_price_adjustment(
                candles, atr, forecast_mech,
                use_price_action=bool(cfg.get("price_action_enabled", True)),
            )
            if atr > 0
            else {"direction": "flat", "score": 0.0, "probability": 0.0,
                  "predicted_move": 0.0, "mechanism": forecast_mech}
        )
        self._trade_prediction[ticket] = prediction
        if not management_enabled:
            # Forecast is always published; SL/TP management is opt-in per bot.
            if conf is not None:
                conf["mgmt_action"] = "off"
                conf["mgmt_reason"] = "trade management is disabled for this bot"
            return
        forecast_alignment = dir_sign * float(prediction.get("score", 0.0))

        be_price = max(float(cfg.get("breakeven_points", 1.5)), atr * 0.5 if atr > 0 else 0.0)
        trail_start_price = max(
            float(cfg.get("trailing_start_points", 2.5)), atr * 0.8 if atr > 0 else 0.0
        )
        base_trail = max(float(cfg.get("trailing_distance", 1.5)), atr * 0.5 if atr > 0 else 0.0)
        min_gap = max(point, atr * 0.1 if atr > 0 else point)
        tp_gap = max(point * 2, atr * 0.2 if atr > 0 else point * 2)

        if candles and atr > 0:
            struct_sl, struct_tp = self._compute_best_stops(direction, entry, candles, atr, digits)
            analyzer = MarketStructureAnalyzer()
            supports = analyzer.support_levels(candles)
            resistances = analyzer.resistance_levels(candles)
        else:
            struct_sl, struct_tp = cur_sl, cur_tp
            supports, resistances = [], []
        # Candidate protective stops (labels describe the chosen action).
        stops: list[tuple[float, str]] = []
        if struct_sl is not None:
            stops.append((float(struct_sl), "structure"))
        if profit_price >= be_price:
            stops.append((entry, "breakeven"))
        if profit_price >= trail_start_price:
            trail = max(base_trail, atr * 0.6 if atr > 0 else base_trail) * vol_mult
            stops.append((current_price - trail if ptype == 0 else current_price + trail, "trail"))
        adverse = (forecast_alignment <= -0.3) or (trend_align <= 0.40) or (cur_conf <= 0.35)
        if profit_price > 0 and adverse:
            lock = (atr * 0.25 if atr > 0 else base_trail)
            stops.append((current_price - lock if ptype == 0 else current_price + lock, "lock"))

        def _clamp_gap(s: float) -> float:
            return min(s, current_price - min_gap) if ptype == 0 else max(s, current_price + min_gap)

        new_sl = cur_sl
        action = "hold"
        if stops:
            clamped = [(_clamp_gap(s), label) for s, label in stops]
            if ptype == 0:
                best_sl, best_label = max(clamped, key=lambda t: t[0])
                if cur_sl is None or best_sl > cur_sl:
                    new_sl, action = best_sl, best_label
            else:
                best_sl, best_label = min(clamped, key=lambda t: t[0])
                if cur_sl is None or best_sl < cur_sl:
                    new_sl, action = best_sl, best_label
        if new_sl is not None:
            new_sl = round(float(new_sl), digits)

        # Best take-profit target: extend with the trend, tighten when fading.
        new_tp = cur_tp
        tp_action = ""
        strong = trend_align >= 0.65 and forecast_alignment >= 0.2
        fading = trend_align <= 0.45 or forecast_alignment <= -0.1
        target = None
        if candles and atr > 0:
            cap = atr * 8.0
            if ptype == 0:
                above = [r for r in resistances if r > current_price + tp_gap]
                if above:
                    target = min(min(above), entry + cap)
            else:
                below = [s for s in supports if s < current_price - tp_gap]
                if below:
                    target = max(max(below), entry - cap)
        if target is not None:
            if ptype == 0:
                if strong and (cur_tp is None or target > cur_tp):
                    new_tp, tp_action = target, "extend_tp"
                elif fading and profit_price > 0 and cur_tp is not None and current_price + tp_gap < target < cur_tp:
                    new_tp, tp_action = target, "tighten_tp"
            else:
                if strong and (cur_tp is None or target < cur_tp):
                    new_tp, tp_action = target, "extend_tp"
                elif fading and profit_price > 0 and cur_tp is not None and cur_tp < target < current_price - tp_gap:
                    new_tp, tp_action = target, "tighten_tp"
        if new_tp is not None:
            new_tp = round(float(new_tp), digits)

        if action == "hold" and tp_action:
            action = tp_action
        elif action != "hold" and tp_action:
            action = action + "+" + tp_action
        reason = "trend %s %.2f | forecast %+.2f | vol %s | %.2fR | conf %.2f" % (
            "with" if trend_align >= 0.5 else "against",
            trend_align, forecast_alignment, vol_regime, r_multiple, cur_conf,
        )
        if conf is not None:
            conf["mgmt_action"] = action
            conf["mgmt_reason"] = reason
            conf["mgmt_r_multiple"] = round(r_multiple, 3)

        # Apply only meaningful changes; SL ratchets, TP never crosses price.
        min_sl_move = max(point, atr * 0.1 if atr > 0 else point)
        min_tp_move = max(point, atr * 0.5 if atr > 0 else point)
        sl_changed = new_sl is not None and (cur_sl is None or abs(new_sl - cur_sl) >= min_sl_move)
        tp_changed = new_tp is not None and (cur_tp is None or abs(new_tp - cur_tp) >= min_tp_move)
        if not (sl_changed or tp_changed):
            return
        if new_sl is None and cur_sl is None:
            return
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
                self._state.add_log(
                    "info", "%s | %s (ticket %s)" % (" ".join(parts), action, ticket)
                )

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
        style_key = style or "intraday"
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

        # ----- price forecast drives the management decision (per-bot) -----
        forecast_mech = str(cfg.get("forecast_mechanism", "balanced"))
        prediction = (
            self._predict_price_adjustment(
                candles, atr, forecast_mech,
                use_price_action=bool(cfg.get("price_action_enabled", True)),
            )
            if atr > 0
            else {"direction": "flat", "score": 0.0, "probability": 0.0,
                  "predicted_move": 0.0, "mechanism": forecast_mech}
        )
        self._trade_prediction[ticket] = prediction
        dir_sign = 1 if ptype == 0 else -1
        # > 0 forecast agrees with the position; < 0 forecast is adverse.
        forecast_alignment = dir_sign * float(prediction.get("score", 0.0))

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
        # Forecast turning against a winning trade -> lock in a tight stop now.
        if forecast_alignment <= -0.25 and profit_price > 0:
            lock = atr * 0.2 if atr > 0 else td
            candidates.append(current_price - lock if ptype == 0 else current_price + lock)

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
        tf_ctx = (
            (self._state.timeframe_contexts or {}).get(self._symbol)
            or self._state.timeframe_context
            or {}
        )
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
        """Recompute the smoothed confidence for one position and act on it.

        Confidence blends the entry confidence, strength-weighted multi-timeframe
        trend alignment, R-normalised P&L and the direction-aligned forecast
        (minus a spread penalty), then EMA-smooths it. Exits require confirmation
        streaks so a single noisy tick cannot force a trade out:
          * smoothed confidence <= exit_low for N ticks -> close (bank profit if
            in the money -> confidence_take_profit, otherwise confidence_stop_loss)
          * smoothed confidence >= tp_high for N ticks and >= tp_min_r -> close
          * a >= giveback_min_r winner retraces past giveback_ratio -> profit_giveback
        """
        ticket = int(pos.get("ticket", 0))
        if ticket == 0:
            return
        conf = self._seed_trade_confidence(pos)
        if not conf:
            return

        decision = conf.get("decision")
        if decision == "exit_requested":
            return  # close sent; wait for the broker to drop the position
        if decision == "exit_failed":
            last = float(conf.get("exit_last_attempt") or 0.0)
            if time.time() - last < 5.0:
                return  # short backoff before retrying the close
            conf["decision"] = "holding"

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
        risk = stop_distance if stop_distance > 0 else 0.0
        r_multiple = (pnl_price / risk) if risk > 0 else None

        trend_score = self._trend_alignment(tf_ctx, direction)
        pred = self._trade_prediction.get(ticket) or {}
        pred_score = float(pred.get("score", 0.0))
        prediction_score = 0.5 + 0.5 * max(-1.0, min(1.0, direction * pred_score))

        # Per-bot confidence mechanism: weights + exit thresholds.
        style = conf.get("style")
        if style not in self._state.bots:
            style = "buy" if ptype == 0 else "sell"
        conf_mech_name = str(
            self._state.bots.get(style, {}).get("confidence_mechanism", "balanced")
        )
        if conf_mech_name not in _CONFIDENCE_MECHANISMS:
            conf_mech_name = "balanced"
        cm = _CONFIDENCE_MECHANISMS[conf_mech_name]
        conf["confidence_mechanism"] = conf_mech_name
        exit_low = float(cm.get("exit_low", _CONF_EXIT_LOW))
        tp_high = float(cm.get("tp_high", _CONF_TP_HIGH))
        conf["exit_low"] = exit_low
        conf["tp_high"] = tp_high

        # --- components (0..1, 0.5 = neutral) -------------------------------
        # P/L is measured in R and squashed with tanh so it actually spans the
        # range:  +1R ≈ 0.93, 0R = 0.50,  -1R ≈ 0.07 (instead of a flat line).
        if r_multiple is not None:
            profit_score = 0.5 + 0.5 * math.tanh(r_multiple / 0.8)
        else:
            profit_score = 0.5

        # Wide spread relative to the stop = slippage risk; shave the score.
        try:
            spread = max(0.0, float(tick.ask) - float(tick.bid))
        except (TypeError, ValueError):
            spread = 0.0
        base_risk = risk if risk > 0 else max(spread, 1e-9)
        spread_penalty = 0.0
        if base_risk > 0 and spread > 0:
            ratio = spread / base_risk
            if ratio > 0.05:
                spread_penalty = min(0.10, (ratio - 0.05) * 0.8)

        w_ent = float(cm.get("entry", 0.30))
        w_trend = float(cm.get("trend", 0.30))
        w_profit = float(cm.get("profit", 0.25))
        w_pred = float(cm.get("prediction", 0.15))
        w_pa = float(cm.get("price_action", 0.15))

        # Structural price-action score for this position's direction. Uses the
        # forecast's embedded snapshot; neutral when absent/disabled.
        pa_info = pred.get("price_action") or {}
        pa_bias = float(pa_info.get("bias", 0.0) or 0.0)
        pa_conf = float(pa_info.get("confidence", 0.0) or 0.0)
        if pa_conf > 0:
            pa_score = 0.5 + 0.5 * max(-1.0, min(1.0, direction * pa_bias))
        else:
            pa_score = 0.5

        wsum = (w_ent + w_trend + w_profit + w_pred + w_pa) or 1.0
        raw = (
            w_ent * entry_conf
            + w_trend * trend_score
            + w_profit * profit_score
            + w_pred * prediction_score
            + w_pa * pa_score
        ) / wsum
        raw = max(0.0, min(1.0, raw - spread_penalty))

        # Exponential smoothing kills single-tick noise / whipsaw.
        alpha = float(cm.get("ema_alpha", 0.45))
        alpha = max(0.05, min(1.0, alpha))
        prev_ema = conf.get("confidence_ema")
        ema = raw if prev_ema is None else (alpha * raw + (1.0 - alpha) * float(prev_ema))
        ema = max(0.0, min(1.0, ema))

        # Track the best R excursion for the give-back guard.
        peak_r = conf.get("peak_r")
        if r_multiple is not None:
            peak_r = r_multiple if peak_r is None else max(float(peak_r), r_multiple)
            conf["peak_r"] = round(float(peak_r), 4)

        # Confirmation streaks (hysteresis): one tick can never force an exit.
        # The low gate widens slightly for trades that are clearly losing (cut
        # the loss sooner) or already in profit (bank it sooner).
        low_floor = exit_low
        if r_multiple is not None:
            if r_multiple <= -0.35:
                low_floor = exit_low + 0.08
            elif r_multiple >= 0.25:
                low_floor = exit_low + 0.05
        low_trigger = ema <= low_floor
        low_streak = int(conf.get("low_streak", 0)) + 1 if low_trigger else 0
        tp_streak = int(conf.get("tp_streak", 0)) + 1 if ema >= tp_high else 0
        conf["low_streak"] = low_streak
        conf["low_floor"] = round(low_floor, 4)
        conf["tp_streak"] = tp_streak
        conf["confidence_ema"] = round(ema, 4)
        conf["current_confidence"] = round(ema, 4)
        conf["trend_score"] = round(trend_score, 4)
        conf["profit_score"] = round(profit_score, 4)
        conf["prediction_score"] = round(prediction_score, 4)
        conf["price_action_score"] = round(pa_score, 4)
        conf["pnl_price"] = round(pnl_price, 2)
        if r_multiple is not None:
            conf["r_multiple"] = round(r_multiple, 4)

        # --- exit rules ------------------------------------------------------
        exit_confirmations = max(1, int(cm.get("exit_confirmations", 2)))
        if low_streak >= exit_confirmations:
            # Confidence collapsed: bank profit if we're up, cut the loss if not.
            reason = "confidence_take_profit" if pnl_price > 0 else "confidence_stop_loss"
            self._exit_position(ticket, reason, conf)
            return

        tp_confirmations = max(1, int(cm.get("tp_confirmations", 2)))
        tp_min_r = float(cm.get("tp_min_r", 0.5))
        if tp_streak >= tp_confirmations and (
            r_multiple is None or r_multiple >= tp_min_r
        ):
            self._exit_position(ticket, "confidence_take_profit", conf)
            return

        # Profit give-back: we were up nicely, momentum faded -> protect it.
        giveback_min_r = float(cm.get("giveback_min_r", 0.8))
        giveback_ratio = float(cm.get("giveback_ratio", 0.5))
        if (
            r_multiple is not None
            and peak_r is not None
            and float(peak_r) >= giveback_min_r
            and r_multiple <= float(peak_r) - max(0.3, giveback_ratio * float(peak_r))
        ):
            self._exit_position(ticket, "profit_giveback", conf)
            return

        conf["decision"] = "holding"

    def _trend_alignment(self, tf_ctx: dict[str, Any], direction: int) -> float:
        """0..1 alignment of a position direction with the multi-TF trend.

        Each timeframe contributes its trend *sign* scaled by the size of its
        move (``change_pct``), so a strong aligned trend scores near 1.0 while a
        flat/choppy one sits near 0.5 — far more reliable than sign alone.
        """
        weighted = 0.0
        total = 0.0
        for tf, weight in (("M5", 1.0), ("M15", 1.5), ("H1", 2.0), ("H4", 2.0)):
            cell = tf_ctx.get(tf) or {}
            trend = cell.get("trend")
            score = 1.0 if trend == "up" else (-1.0 if trend == "down" else 0.0)
            try:
                change = abs(float(cell.get("change_pct") or 0.0))
            except (TypeError, ValueError):
                change = 0.0
            strength = min(1.0, change / 0.25)  # a 0.25% move = full strength
            weighted += weight * score * strength
            total += weight
        average = weighted / total if total else 0.0
        dot = max(-1.0, min(1.0, direction * average))
        return 0.5 + 0.5 * dot

    def _exit_position(self, ticket: int, reason: str, conf: dict[str, Any] | None = None) -> None:
        """Close a position for a confidence reason and record the attempt.

        The tracking record is intentionally kept on success: ``_detect_closed_trades``
        removes it once the broker no longer lists the position, which also writes
        the closed-trade journal entry (with forecast/mgmt context).
        """
        record = conf if conf is not None else self._trade_confidence.get(ticket)
        now = time.time()
        if record is not None:
            last = float(record.get("exit_last_attempt") or 0.0)
            if record.get("decision") in {"exit_requested", "exit_failed"} and now - last < 5.0:
                return
            record["exit_last_attempt"] = now
        ok = self._broker.close_position(ticket)
        if ok:
            self._state.add_log(
                "info",
                "confidence exit: %s (ticket %s)" % (reason, ticket),
            )
            if record is not None:
                record["decision"] = "exit_requested"
                record["exit_reason"] = reason
        else:
            _LOG.warning("failed to close position %s (%s)", ticket, reason)
            if record is not None:
                record["decision"] = "exit_failed"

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
        the style from the deal comment (e.g. \"buy_ranging\" -> buy).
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
            pred = self._trade_prediction.pop(ticket, None)
            if meta is not None:
                if pred:
                    meta["forecast_score"] = pred.get("score")
                    meta["forecast_direction"] = pred.get("direction")
                    if pred.get("mechanism"):
                        meta["forecast_mechanism"] = pred.get("mechanism")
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
            "symbol": meta.get("symbol") or self._symbol,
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
            "confidence_mechanism": meta.get("confidence_mechanism"),
            "forecast_mechanism": meta.get("forecast_mechanism"),
            "forecast_score": meta.get("forecast_score"),
            "forecast_direction": meta.get("forecast_direction"),
            "strategy_mode": meta.get("strategy_mode"),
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

        # Counter-trend kill-switch: pause the bot after consecutive losses.
        if meta.get("strategy_mode") == "counter":
            bot_style = meta.get("style")
            bot_cfg = self._state.bots.get(bot_style, {})
            max_losses = int(bot_cfg.get("counter_max_consecutive_losses", 3))
            cooldown = float(bot_cfg.get("counter_cooldown_seconds", 3600))
            if profit <= 0:
                streak = self._counter_streak.get(bot_style, 0) + 1
                self._counter_streak[bot_style] = streak
                if streak >= max_losses:
                    self._counter_cooldown_until[bot_style] = time.time() + cooldown
                    self._counter_streak[bot_style] = 0
                    self._state.add_log(
                        "warning",
                        f"{bot_style} counter-trend: {max_losses} consecutive losses -> "
                        f"pausing counter mode for {int(cooldown)}s",
                    )
            else:
                self._counter_streak[bot_style] = 0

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