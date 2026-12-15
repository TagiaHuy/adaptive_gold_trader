"""Dedicated XAUUSD trend bot - stop-order straddle with SL-only exits.

Operating model
---------------
* Continuously keeps a **Buy Stop** above the market and a **Sell Stop** below it
  and **re-prices both as price moves**, so they always sit a fixed ATR distance
  from the current price (a trailing scalping straddle).
* Both carry a stop-loss only (no take-profit): exits happen through the SL.
* Entry distance, stop distance and trailing are all expressed in ATR multiples,
  and the side aligned with the higher-timeframe trend is placed slightly closer
  while the counter-trend side is pushed further out.
* When a stop order fills, the opposite pending order is cancelled and the trade
  is managed **SL-only**: while the trade is in profit the SL trails behind price
  (ratchet only, never loosens); while it is in loss the SL is left untouched.
* As soon as the position disappears (SL hit / manual close) the bot cancels any
  leftovers and immediately places a fresh Buy Stop / Sell Stop pair.

The class is broker-agnostic: it receives the broker adapter, an ``OrderBuilder``,
live ticks/positions/pending orders and candles, and returns a status dict for
the dashboard. This keeps it fully unit-testable with fakes.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from typing import Any

from app.analysis.trend_analyzer import TrendAnalyzer, TrendDirection
from app.core.models import Candle, TradeDirection

COMMENT_TAG = "xau_trend"


@dataclass
class XauTrendSettings:
    """Tunables for the XAUUSD trend bot (all distances in ATR multiples)."""

    enabled: bool = False
    symbol: str = "XAUUSD"
    trend_timeframe: str = "M1"
    volume: float = 0.01
    entry_buffer_atr: float = 0.50
    stop_atr: float = 1.00
    trail_start_atr: float = 0.0
    trail_lock_atr: float = 0.05
    trail_distance_atr: float = 0.20
    min_trail_step_atr: float = 0.03
    max_spread_atr: float = 0.35
    reprice_step_atr: float = 0.10
    reprice_min_seconds: float = 1.0
    cancel_opposite_on_fill: bool = True
    single_side_trail: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "XauTrendSettings":
        settings = cls()
        if not isinstance(raw, dict):
            return settings
        for item in fields(cls):
            if item.name not in raw:
                continue
            value = raw[item.name]
            current = getattr(settings, item.name)
            try:
                if isinstance(current, bool):
                    setattr(settings, item.name, bool(value))
                elif isinstance(current, int) and not isinstance(current, bool):
                    setattr(settings, item.name, int(value))
                elif isinstance(current, float):
                    setattr(settings, item.name, float(value))
                else:
                    setattr(settings, item.name, str(value))
            except (TypeError, ValueError):
                continue
        return settings


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


class XauTrendBot:
    """Buy-Stop / Sell-Stop trend straddle with SL-only trailing exits."""

    def __init__(self, settings: XauTrendSettings | None = None) -> None:
        self.settings = settings or XauTrendSettings()
        self._trend_analyzer = TrendAnalyzer()
        self._had_position = False
        self._last_reprice = 0.0
        self._last_error: str | None = None
        self._last_reprice_errors: list[dict[str, Any]] = []
        self._last_mid: float | None = None
        self._last_trail_side: str | None = None
        self._status: dict[str, Any] = {
            "enabled": False,
            "symbol": self.settings.symbol,
            "trend": "none",
            "action": "idle",
            "updated": None,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def is_ours(item: dict[str, Any]) -> bool:
        """True when a position/order belongs to this bot (comment tag)."""
        return str(item.get("comment", "") or "").lower().startswith(COMMENT_TAG)

    @staticmethod
    def _is_buy_order(order: dict[str, Any]) -> bool:
        """Buy stops use even MT5 order types (2=buy_limit, 4=buy_stop)."""
        try:
            otype = int(order.get("type", -1))
        except (TypeError, ValueError):
            return False
        return otype >= 0 and otype % 2 == 0

    @staticmethod
    def _atr(candles: list[Candle], period: int = 14) -> float:
        if len(candles) < 2:
            return 0.0
        window = candles[-(period + 1) :]
        ranges: list[float] = []
        for prev, cur in zip(window, window[1:]):
            ranges.append(
                max(
                    float(cur.high) - float(cur.low),
                    abs(float(cur.high) - float(prev.close)),
                    abs(float(cur.low) - float(prev.close)),
                )
            )
        return (sum(ranges) / len(ranges)) if ranges else 0.0

    def _trend_read(self, candles: list[Candle], atr: float) -> tuple[str, float]:
        """Return (trend name, strength 0..1) from EMA alignment + structure."""
        if not candles or len(candles) < 25:
            return "none", 0.0
        try:
            trend = self._trend_analyzer.detect_trend(candles)
        except Exception:
            trend = TrendDirection.NONE
        name = "up" if trend == TrendDirection.UP else (
            "down" if trend == TrendDirection.DOWN else "none"
        )
        strength = 0.0
        if name != "none" and atr > 0:
            closes = [c.close for c in candles[-25:]]
            fast = sum(closes[-10:]) / 10.0
            slow = sum(closes) / len(closes)
            strength = _clamp(abs(fast - slow) / (atr * 1.5), 0.0, 1.0)
        return name, round(strength, 4)

    @staticmethod
    def _round(price: float, spec: Any) -> float:
        digits = int(getattr(spec, "digits", 2) or 2)
        return round(float(price), digits)

    def _volume(self, spec: Any) -> float:
        step = float(getattr(spec, "volume_step", 0.01) or 0.01)
        minimum = float(getattr(spec, "volume_min", step) or step)
        maximum = float(getattr(spec, "volume_max", 100.0) or 100.0)
        wanted = max(minimum, float(self.settings.volume or minimum))
        steps = max(1, round(wanted / step))
        volume = steps * step
        return round(_clamp(volume, minimum, maximum), 8)

    def status(self) -> dict[str, Any]:
        return dict(self._status)

    # ------------------------------------------------------------------
    # Main step (called once per engine tick)
    # ------------------------------------------------------------------
    def step(
        self,
        *,
        tick: Any,
        spec: Any,
        candles: list[Candle],
        positions: list[dict[str, Any]],
        pending: list[dict[str, Any]],
        broker: Any,
        builder: Any,
        settings: dict[str, Any] | None = None,
        tick_provider: Any = None,
    ) -> dict[str, Any]:
        """Advance the bot by one tick and return its status snapshot."""
        self.settings = (
            XauTrendSettings.from_dict(settings) if settings is not None else self.settings
        )
        cfg = self.settings
        now_iso = datetime.now(UTC).isoformat()
        if not cfg.enabled:
            self._status = {
                "enabled": False,
                "profile": "scalping",
                "symbol": cfg.symbol,
                "trend": "none",
                "action": "disabled",
                "updated": now_iso,
            }
            return dict(self._status)

        bid = float(tick.bid)
        ask = float(tick.ask)
        self._last_error = None
        self._last_reprice_errors = []
        self._last_trail_side = None
        atr = self._atr(candles)
        if atr <= 0:
            atr = max(ask - bid, 0.0) or 0.01
        trend, strength = self._trend_read(candles, atr)

        ours_pos = [p for p in positions if self.is_ours(p)]
        ours_pending = [o for o in pending if self.is_ours(o)]

        # Crossed / zero quotes would put stop orders inside the market (broker
        # rejects with "Invalid price"); skip this tick instead of mispricing.
        if bid <= 0 or ask <= 0 or ask <= bid:
            return self._snapshot(
                cfg, "none", 0.0, atr, "bad_quote",
                ours_pos=ours_pos, ours_pending=ours_pending, trail_locked=False,
            )

        # 1) Manage the open trade: SL-only, trail in profit, never move in loss.
        if ours_pos:
            self._had_position = True
            pos = ours_pos[0]
            ticket = int(pos.get("ticket", 0) or 0)
            ptype = int(pos.get("type", 0) or 0)
            entry = float(pos.get("price_open", 0.0) or 0.0)
            sl = float(pos.get("sl", 0.0) or 0.0)
            # Ignore the pending order that produced this position (may still be
            # listed for a tick) before cancelling the rest (OCO).
            ours_pending = [
                o for o in ours_pending
                if str(o.get("ticket", "")) != str(pos.get("ticket", ""))
            ]
            if cfg.cancel_opposite_on_fill:
                for order in ours_pending:
                    broker.cancel_order(order.get("ticket"))
                ours_pending = []
            action = "holding"
            trail_locked = False
            self._last_error = None
            point = max(float(getattr(spec, "point", 0.01) or 0.01), 1e-9)
            min_gap = max(
                point * 2.0,
                float(getattr(spec, "stop_level", 0.0) or 0.0) * point * 1.5,
            )
            lock_floor_atr = cfg.trail_lock_atr * atr
            trail_gap = cfg.trail_distance_atr * atr
            min_step = max(point, cfg.min_trail_step_atr * atr)
            start = cfg.trail_start_atr * atr
            profit = (bid - entry) if ptype == 0 else (entry - ask)
            if profit < 0:
                action = "hold_loss"
            elif profit <= 0:
                action = "waiting_for_trail"
            elif sl > 0 and profit < start:
                action = "waiting_for_trail"
            else:
                # Trail behind price only when a *valid* locked level exists: the
                # SL must clear the broker stop level and the spread, otherwise
                # the modify is rejected ("Invalid stops") or would not lock.
                upper = max(bid, ask)
                lower = min(bid, ask)
                if ptype == 0:
                    floor = entry + lock_floor_atr
                    allowed = lower - min_gap  # buy SL is validated against Bid
                    candidate = (
                        None
                        if allowed < floor
                        else min(max(bid - trail_gap, floor), allowed)
                    )
                else:
                    floor = entry - lock_floor_atr
                    allowed = upper + min_gap  # sell SL is validated against Ask
                    candidate = (
                        None
                        if allowed > floor
                        else max(min(ask + trail_gap, floor), allowed)
                    )
                if candidate is None:
                    action = "hold_trailing"  # wait for enough profit to lock
                else:
                    candidate = self._round(candidate, spec)
                    improves = sl <= 0 or (
                        candidate > sl + min_step
                        if ptype == 0
                        else candidate < sl - min_step
                    )
                    if improves:
                        ok = broker.modify_position(ticket, candidate, 0.0)
                        if not ok:
                            # Transient rejection (price moved inside the gap):
                            # retry, then step slightly further from price.
                            time.sleep(0.12)
                            ok = broker.modify_position(ticket, candidate, 0.0)
                        if not ok:
                            alt = self._round(
                                candidate - min_gap * 0.5
                                if ptype == 0
                                else candidate + min_gap * 0.5,
                                spec,
                            )
                            alt_improves = sl <= 0 or (
                                alt > sl + min_step
                                if ptype == 0
                                else alt < sl - min_step
                            )
                            if alt_improves:
                                time.sleep(0.1)
                                ok = broker.modify_position(ticket, alt, 0.0)
                                if ok:
                                    candidate = alt
                        if ok:
                            sl = candidate
                            pos["sl"] = candidate
                            trail_locked = True
                            action = "trail_profit"
                        else:
                            action = "trail_failed"
                            self._last_error = (
                                "broker rejected SL %.5f (current %.5f, "
                                "entry %.5f, min_gap %.5f)"
                                % (candidate, sl, entry, min_gap)
                            )
                    else:
                        action = "hold_trailing"
            if not cfg.cancel_opposite_on_fill and ours_pending:
                # Keep the resting side(s) trailing the price as well.
                self._reprice_orders(cfg, ours_pending, tick, spec, broker, atr)
            return self._snapshot(
                cfg, trend, strength, atr, action,
                ours_pos=ours_pos, ours_pending=ours_pending,
                trail_locked=trail_locked, profit=profit,
            )

        # 2) Flat: always keep a complete Buy Stop + Sell Stop pair alive.
        buys = [o for o in ours_pending if self._is_buy_order(o)]
        sells = [o for o in ours_pending if not self._is_buy_order(o)]
        # De-duplicate only true duplicates: never cancel a lone survivor.
        for order in buys[1:] + sells[1:]:
            broker.cancel_order(order.get("ticket"))
        buys = buys[:1]
        sells = sells[:1]
        ours_pending = buys + sells
        if self._had_position:
            self._had_position = False
            action = "rearmed"
        else:
            action = "placing"

        if buys and sells:
            if action == "placing":
                action = self._reprice_pair(
                    cfg, buys[0], sells[0], tick, spec, broker, atr
                )
                if action != "repriced":
                    action = "pending"
            return self._snapshot(
                cfg, trend, strength, atr, action,
                ours_pos=[], ours_pending=ours_pending, trail_locked=False,
            )

        # Spread guard before adding to / creating the pair.
        spread = ask - bid
        if spread > cfg.max_spread_atr * atr:
            return self._snapshot(
                cfg, trend, strength, atr, "spread_too_wide",
                ours_pos=[], ours_pending=ours_pending, trail_locked=False,
            )

        if buys or sells:
            # One side survived (e.g. an OCO-off fill or an external cancel):
            # add the missing side instead of deleting the untouched order.
            missing = TradeDirection.SELL if buys else TradeDirection.BUY
            return self._place_pair(
                cfg, trend, strength, atr, tick, spec, builder, broker,
                "pair_completed", tick_provider, sides=(missing,),
                keep=ours_pending,
            )
        return self._place_pair(
            cfg, trend, strength, atr, tick, spec, builder, broker, action,
            tick_provider,
        )

    # ------------------------------------------------------------------
    # Entry placement and status
    # ------------------------------------------------------------------
    def _safe_buffer(
        self, cfg: XauTrendSettings, atr: float, spec: Any, spread: float = 0.0
    ) -> float:
        """Entry distance that is always legal for this broker.

        A very small ``entry_buffer_atr`` (e.g. 0.1) can put stop orders inside
        the spread / minimum stop distance, which MT5 rejects as "Invalid
        price". Keep a safe floor: a quarter ATR, half the spread plus two stop
        levels, and a few points.
        """
        point = max(float(getattr(spec, "point", 0.01) or 0.01), 1e-9)
        stops = float(getattr(spec, "stop_level", 0.0) or 0.0) * point
        floor = max(0.25 * atr, spread * 0.5 + stops * 2.0, point * 5.0)
        return max(cfg.entry_buffer_atr * atr, floor)

    def _place_pair(
        self,
        cfg: XauTrendSettings,
        trend: str,
        strength: float,
        atr: float,
        tick: Any,
        spec: Any,
        builder: Any,
        broker: Any,
        action: str,
        tick_provider: Any = None,
        sides: tuple[TradeDirection, ...] | None = None,
        keep: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Place the requested side(s); never leave half a straddle resting."""
        wanted = sides or (TradeDirection.BUY, TradeDirection.SELL)
        entries: list[dict[str, Any]] = []
        ok = False
        extra = 0.0
        stop_dist = cfg.stop_atr * atr
        volume = self._volume(spec)
        for attempt in (1, 2):
            # Refresh the quote right before pricing the stops: gold can move
            # enough in a few milliseconds to put a tight stop inside the market.
            if callable(tick_provider):
                try:
                    fresh = tick_provider()
                except Exception:
                    fresh = None
                if (
                    fresh is not None
                    and float(getattr(fresh, "ask", 0.0) or 0.0) > 0
                    and float(getattr(fresh, "bid", 0.0) or 0.0) > 0
                    and float(fresh.ask) > float(fresh.bid)
                ):
                    tick = fresh
            bid = float(tick.bid)
            ask = float(tick.ask)
            upper = max(bid, ask)
            lower = min(bid, ask)
            spread = upper - lower
            buffer = self._safe_buffer(cfg, atr, spec, spread) + extra
            buy_price = self._round(upper + buffer, spec)
            sell_price = self._round(lower - buffer, spec)
            self._last_mid = (upper + lower) / 2.0
            self._last_trail_side = None
            entries = []
            for direction, price, stop in (
                (TradeDirection.BUY, buy_price, buy_price - stop_dist),
                (TradeDirection.SELL, sell_price, sell_price + stop_dist),
            ):
                if direction not in wanted:
                    continue
                try:
                    order = builder.build(
                        direction=direction,
                        volume=volume,
                        spec=spec,
                        price=price,
                        stop_loss=self._round(stop, spec),
                        take_profit=None,
                        strategy="xau_trend",
                        comment=COMMENT_TAG,
                    )
                    result = broker.place_stop_order(order, price)
                    entries.append(
                        {
                            "direction": str(direction),
                            "price": price,
                            "stop_loss": self._round(stop, spec),
                            "ticket": getattr(result, "broker_ticket", None),
                            "status": str(getattr(result, "status", "")),
                            "reason": getattr(result, "reason", None),
                            "attempt": attempt,
                        }
                    )
                except Exception as exc:  # keep the other side alive
                    entries.append(
                        {
                            "direction": str(direction),
                            "price": price,
                            "attempt": attempt,
                            "error": str(exc),
                        }
                    )
            placed = [item for item in entries if item.get("ticket")]
            ok = len(placed) == len(wanted)
            if not ok:
                # Never leave a half straddle resting: drop whatever did fill,
                # widen the distance and retry the whole request once.
                for item in placed:
                    broker.cancel_order(item["ticket"])
                    item["ticket"] = None
                    item["status"] = "cancelled_partial"
                extra = max(buffer * 0.5, atr * 0.25)
                continue
            break
        shown = list(keep or [])
        for item in entries:
            if not item.get("ticket"):
                continue
            is_buy = "buy" in str(item.get("direction", "")).lower()
            shown.append(
                {
                    "ticket": str(item["ticket"]),
                    "type": 4 if is_buy else 5,
                    "price_open": float(item.get("price") or 0.0),
                    "comment": COMMENT_TAG,
                }
            )
        return self._snapshot(
            cfg, trend, strength, atr,
            "pair_completed" if ok and keep is not None
            else "entries_placed" if ok else "place_failed",
            ours_pos=[], ours_pending=shown if keep is not None else [],
            trail_locked=False, entries=entries,
        )

    def _reprice_pair(
        self,
        cfg: XauTrendSettings,
        buy_order: dict[str, Any],
        sell_order: dict[str, Any],
        tick: Any,
        spec: Any,
        broker: Any,
        atr: float,
    ) -> str:
        """Backwards-compatible pair wrapper around :meth:`_reprice_orders`."""
        return self._reprice_orders(
            cfg, [buy_order, sell_order], tick, spec, broker, atr
        )

    def _reprice_orders(
        self,
        cfg: XauTrendSettings,
        orders: list[dict[str, Any]],
        tick: Any,
        spec: Any,
        broker: Any,
        atr: float,
    ) -> str:
        """Keep the stop *behind* price trailing it.

        Default (``single_side_trail``): only one side moves per pass — the stop
        behind the move (price up -> Sell Stop trails up behind price, price
        down -> Buy Stop trails down behind price); the opposite stop stays put
        as the breakout entry, so both are never re-priced in the same tick.
        With ``single_side_trail`` disabled both sides are re-priced together.
        Both modes honour ``reprice_step_atr`` / ``reprice_min_seconds``.
        """
        if not orders:
            return "pending"
        now = time.time()
        if (
            cfg.reprice_min_seconds > 0
            and (now - self._last_reprice) < cfg.reprice_min_seconds
        ):
            return "pending"
        point = max(float(getattr(spec, "point", 0.01) or 0.01), 1e-9)
        step = max(point * 2.0, cfg.reprice_step_atr * atr)
        stop_dist = cfg.stop_atr * atr
        upper = max(float(tick.bid), float(tick.ask))
        lower = min(float(tick.bid), float(tick.ask))
        buffer = self._safe_buffer(cfg, atr, spec, upper - lower)
        mid = (upper + lower) / 2.0
        prev_mid = self._last_mid
        self._last_mid = mid
        direction = 0
        if prev_mid is not None:
            delta = mid - prev_mid
            if delta > point * 0.5:
                direction = 1
            elif delta < -point * 0.5:
                direction = -1
        if cfg.single_side_trail:
            self._last_trail_side = (
                "buy" if direction < 0 else "sell" if direction > 0 else None
            )
        else:
            self._last_trail_side = None
        want_buy = direction < 0
        planned: list[tuple[float, dict[str, Any], bool, float, float]] = []
        for order in orders:
            is_buy = self._is_buy_order(order)
            if cfg.single_side_trail and (direction == 0 or is_buy != want_buy):
                continue
            target = self._round(
                (upper + buffer) if is_buy else (lower - buffer),
                spec,
            )
            current = float(order.get("price_open", order.get("price", 0.0)) or 0.0)
            drift = abs(target - current)
            if drift < step:
                continue
            planned.append((drift, order, is_buy, target, current))
        # Eligible side(s), biggest drift first: a throttled/soft-rejected
        # request can then never starve the more urgent stop.
        planned.sort(key=lambda item: item[0], reverse=True)
        moved = False
        failures: list[dict[str, Any]] = []
        for drift, order, is_buy, target, current in planned:
            stop = self._round(
                target - stop_dist if is_buy else target + stop_dist, spec
            )
            ok = broker.modify_order(
                order.get("ticket"), price=target, stop_loss=stop
            )
            if not ok:
                # Transient broker rejections (busy / stale order context) are
                # common when both sides move in the same tick: retry once.
                time.sleep(0.15)
                ok = broker.modify_order(
                    order.get("ticket"), price=target, stop_loss=stop
                )
            if ok:
                order["price_open"] = target
                order["sl"] = stop
                moved = True
                continue
            err = getattr(broker, "last_order_error", None)
            failures.append(
                {
                    "ticket": str(order.get("ticket", "")),
                    "side": "buy" if is_buy else "sell",
                    "target": target,
                    "current": current,
                    "drift": round(drift, 5),
                    "retcode": err[0] if err else None,
                    "reason": err[1] if err else "modify rejected",
                }
            )
        if failures:
            self._last_reprice_errors = failures
        if moved:
            self._last_reprice = now
            return "repriced"
        return "pending"


    def _snapshot(
        self,
        cfg: XauTrendSettings,
        trend: str,
        strength: float,
        atr: float,
        action: str,
        *,
        ours_pos: list[dict[str, Any]],
        ours_pending: list[dict[str, Any]],
        trail_locked: bool,
        profit: float | None = None,
        entries: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        position = None
        if ours_pos:
            pos = ours_pos[0]
            ptype = int(pos.get("type", 0) or 0)
            position = {
                "ticket": str(pos.get("ticket", "")),
                "side": "buy" if ptype == 0 else "sell",
                "entry": float(pos.get("price_open", 0.0) or 0.0),
                "sl": float(pos.get("sl", 0.0) or 0.0),
                "profit": round(float(profit or 0.0), 5),
            }
        pending_list: list[dict[str, Any]] = []
        for order in ours_pending:
            try:
                otype = int(order.get("type", -1))
            except (TypeError, ValueError):
                otype = -1
            pending_list.append(
                {
                    "ticket": str(order.get("ticket", "")),
                    "side": "buy" if otype >= 0 and otype % 2 == 0 else "sell",
                    "price": float(
                        order.get("price_open", order.get("price", 0.0)) or 0.0
                    ),
                }
            )
        status: dict[str, Any] = {
            "enabled": True,
            "profile": "scalping",
            "symbol": cfg.symbol,
            "trend": trend,
            "trend_strength": strength,
            "atr": round(atr, 5),
            "action": action,
            "position": position,
            "pending": pending_list,
            "trail_locked": bool(trail_locked),
            "updated": datetime.now(UTC).isoformat(),
        }
        if entries is not None:
            status["entries"] = entries
        if self._last_error:
            status["error"] = self._last_error
        if self._last_reprice_errors:
            status["reprice_errors"] = list(self._last_reprice_errors)
        if self._last_trail_side:
            status["trail_side"] = self._last_trail_side
        self._status = status
        return dict(status)

