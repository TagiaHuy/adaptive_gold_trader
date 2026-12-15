"""MetaTrader 5 broker adapter.

Uses the ``MetaTrader5`` Python package (Windows-only) to connect to a
locally running MT5 terminal. All MT5 imports are lazy so this module can
be imported on Linux / CI without the package installed.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from dotenv import load_dotenv

from app.broker.base_broker import BaseBroker
from app.core.models import (
    OrderStatus,
    SymbolSpecification,
    Tick,
    TradeDirection,
)
from app.execution.types import (
    ExecutionResult,
    FillingMode,
    OrderRequest,
)

_LOG = logging.getLogger("adaptive_gold_trader")


def _mt5():
    """Lazy import of the MetaTrader5 package."""
    import MetaTrader5 as mt5  # noqa: N813 - conventional MT5 alias

    return mt5


def _mt5_const(name: str, default: int = 0) -> int:
    """Read an MT5 constant lazily, returning a default if missing."""
    mt5 = _mt5()
    return getattr(mt5, name, default)


# Instrument groups to exclude from the symbol dropdown: US equities/ETFs and
# bond CFDs are not "currency" instruments. Matched case-insensitively against
# the first segment of the symbol's group path (e.g. "Stocks\\...").
_EXCLUDED_SYMBOL_GROUPS = {"stocks", "etf", "bond cfds", "247 product"}


def list_available_symbols() -> list[dict[str, Any]]:
    """Return tradable symbols currently visible on the connected MT5 terminal.

    ``trade_mode`` values: 0 = disabled, 1 = long only, 2 = short only,
    3 = close only, 4 = fully tradable. Only modes that allow opening a new
    position are returned, and equity/ETF/bond groups are filtered out so the
    dropdown focuses on forex, metals, crypto and index/energy instruments.
    MetaTrader5 is imported lazily so this function stays importable on
    Linux / CI without the package installed.
    """
    mt5 = _mt5()
    syms = mt5.symbols_get()
    if not syms:
        return []
    tradable = {1, 2, 4}
    result: list[dict[str, Any]] = []
    for s in syms:
        d = s._asdict() if hasattr(s, "_asdict") else dict(s)
        name = str(d.get("name", "")).strip()
        if not name:
            continue
        if int(d.get("trade_mode", 4)) not in tradable:
            continue
        path = str(d.get("path", ""))
        top = path.split("\\", 1)[0].strip().lower() if path else ""
        if top in _EXCLUDED_SYMBOL_GROUPS:
            continue
        result.append(
            {
                "symbol": name,
                "description": str(d.get("description", "")),
                "path": str(d.get("path", "")),
                "digits": int(d.get("digits", 2)),
            }
        )
    result.sort(key=lambda x: (x["path"].lower(), x["symbol"].lower()))
    return result


class MT5Adapter(BaseBroker):
    """MetaTrader 5 broker adapter."""

    def __init__(self) -> None:
        load_dotenv()
        self._path = os.getenv(
            "MT5_PATH", r"C:\Program Files\MetaTrader 5\terminal64.exe"
        )
        self._login = int(os.getenv("MT5_LOGIN", "0"))
        self._password = os.getenv("MT5_PASSWORD", "")
        self._server = os.getenv("MT5_SERVER", "MetaQuotes-Demo")
        self._timeout = int(os.getenv("MT5_TIMEOUT", "60000"))
        self._magic = int(os.getenv("EXECUTION_MAGIC_NUMBER", "20241001"))
        self._deviation = int(os.getenv("EXECUTION_DEVIATION_POINTS", "10"))
        self._connected = False
        self._last_error = ""
        self.last_order_error: tuple[int | None, str] | None = None

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    def initialize(self) -> bool:
        mt5 = _mt5()
        ok = mt5.initialize(
            path=self._path,
            login=self._login,
            password=self._password,
            server=self._server,
            timeout=self._timeout,
        )
        self._connected = bool(ok)
        if not self._connected:
            err = mt5.last_error()
            raise ConnectionError(f"MT5 initialize failed: {err}")
        return True

    def shutdown(self) -> None:
        mt5 = _mt5()
        mt5.shutdown()
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def current_credentials(self) -> tuple[int, str, str]:
        """Return the currently configured (login, password, server)."""
        return (self._login, self._password, self._server)

    def reconnect(
        self,
        login: int | None = None,
        password: str | None = None,
        server: str | None = None,
        path: str | None = None,
    ) -> bool:
        """Switch to another account/terminal. Returns True on success.

        Uses ``mt5.login()`` on the existing terminal connection when
        possible (the reliable way to switch accounts), falling back to a
        full shutdown+initialize. Records the failure reason in
        ``self._last_error``.
        """
        mt5 = _mt5()
        self._last_error = ""
        target_login = self._login if login is None else int(login)
        target_password = self._password if password is None else str(password)
        target_server = self._server if server is None else str(server)

        # Preferred: switch account on the already-initialized connection.
        if self._connected:
            for attempt in range(3):
                try:
                    if mt5.login(
                        target_login, password=target_password, server=target_server
                    ):
                        self._login = target_login
                        self._password = target_password
                        self._server = target_server
                        return True
                    err = mt5.last_error()
                    self._last_error = f"login failed: {err}"
                    # -10005 = IPC timeout: transient (terminal busy); retry.
                    if err and err[0] == -10005 and attempt < 2:
                        time.sleep(2.0)
                        continue
                    return False  # keep the existing working connection
                except Exception as exc:
                    self._last_error = f"login exception: {exc}"
                    return False
            return False  # exhausted IPC-timeout retries; keep old connection

        # Not currently connected: full shutdown + initialize.
        try:
            mt5.shutdown()
        except Exception:
            pass
        self._connected = False
        self._login = target_login
        self._password = target_password
        self._server = target_server
        if path is not None:
            self._path = str(path)
        ok = mt5.initialize(
            path=self._path,
            login=self._login,
            password=self._password,
            server=self._server,
            timeout=self._timeout,
        )
        self._connected = bool(ok)
        if not ok:
            self._last_error = f"initialize failed: {mt5.last_error()}"
        return self._connected

    # ------------------------------------------------------------------
    # Account
    # ------------------------------------------------------------------
    def get_account_info(self) -> dict[str, Any]:
        mt5 = _mt5()
        info = mt5.account_info()
        if info is None:
            return {}
        return info._asdict() if hasattr(info, "_asdict") else dict(info)

    # ------------------------------------------------------------------
    # Symbols
    # ------------------------------------------------------------------
    def get_symbol_spec(self, symbol: str) -> SymbolSpecification | None:
        mt5 = _mt5()
        mt5.symbol_select(symbol, True)
        info = mt5.symbol_info(symbol)
        if info is None:
            return None
        d = info._asdict() if hasattr(info, "_asdict") else dict(info)
        return SymbolSpecification(
            symbol=str(d.get("name", symbol)),
            base_symbol=str(d.get("name", symbol)),
            digits=int(d.get("digits", 2)),
            point=float(d.get("point", 0.01)),
            tick_size=float(d.get("trade_tick_size", 0.01)),
            tick_value=float(d.get("trade_tick_value", 1.0)),
            contract_size=float(d.get("trade_contract_size", 100.0)),
            volume_min=float(d.get("volume_min", 0.01)),
            volume_max=float(d.get("volume_max", 100.0)),
            volume_step=float(d.get("volume_step", 0.01)),
            stop_level=float(d.get("trade_stops_level", 0)),
            freeze_level=float(d.get("trade_freeze_level", 0)),
            trade_mode=str(d.get("trade_mode", "full")),
            currency_base=str(d.get("currency_base", "USD")),
            currency_profit=str(d.get("currency_profit", "USD")),
            currency_margin=str(d.get("currency_margin", "USD")),
        )

    def get_tick(self, symbol: str) -> Tick | None:
        mt5 = _mt5()
        mt5.symbol_select(symbol, True)
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            return None
        d = tick._asdict() if hasattr(tick, "_asdict") else dict(tick)
        bid = float(d.get("bid", 0.0))
        ask = float(d.get("ask", 0.0))
        # Right after symbol_select, the terminal may briefly report 0 prices.
        if bid <= 0 or ask <= 0 or ask <= bid:
            return None
        return Tick(
            symbol=symbol,
            bid=bid,
            ask=ask,
            timestamp=datetime.fromtimestamp(int(d.get("time", 0)), tz=UTC),
            volume=float(d.get("volume", 0)) if d.get("volume") else None,
        )

    # ------------------------------------------------------------------
    # Order execution (OrderExecutor protocol)
    # ------------------------------------------------------------------
    def place_order(
        self, order: OrderRequest, market_bid: float, market_ask: float
    ) -> ExecutionResult:
        mt5 = _mt5()

        if not self._connected:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "not_connected"
            )

        if market_bid <= 0 or market_ask <= 0:
            return ExecutionResult(
                order.internal_id,
                OrderStatus.REJECTED,
                0.0,
                0.0,
                "invalid_market",
            )

        if order.direction == TradeDirection.BUY:
            order_type = _mt5_const("ORDER_TYPE_BUY")
            price = market_ask
        else:
            order_type = _mt5_const("ORDER_TYPE_SELL")
            price = market_bid

        filling_map = {
            FillingMode.FOK: _mt5_const("ORDER_FILLING_FOK"),
            FillingMode.IOC: _mt5_const("ORDER_FILLING_IOC"),
            FillingMode.RETURN: _mt5_const("ORDER_FILLING_RETURN"),
        }
        type_filling = filling_map.get(
            order.filling_mode, _mt5_const("ORDER_FILLING_IOC")
        )

        request = {
            "action": _mt5_const("TRADE_ACTION_DEAL"),
            "symbol": order.symbol,
            "volume": order.volume,
            "type": order_type,
            "price": price,
            "sl": order.stop_loss or 0.0,
            "tp": order.take_profit or 0.0,
            "deviation": self._deviation,
            "type_filling": type_filling,
            "magic": self._magic,
            "comment": order.comment or "adaptive_gold_trader",
        }

        result = mt5.order_send(request)
        if result is None:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "no_result"
            )

        retcode = result.retcode
        status = self._retcode_to_status(retcode)

        return ExecutionResult(
            internal_id=order.internal_id,
            status=status,
            filled_volume=float(result.volume),
            avg_price=float(result.price),
            reason=getattr(result, "comment", None) or None,
            broker_ticket=str(result.order) if result.order else None,
        )

    def submit(
        self, order: OrderRequest, market_bid: float, market_ask: float
    ) -> ExecutionResult:
        """Alias for :meth:`place_order` to satisfy the OrderExecutor protocol."""
        return self.place_order(order, market_bid, market_ask)

    def place_limit_order(
        self, order: OrderRequest, limit_price: float
    ) -> ExecutionResult:
        """Place a pending BUY LIMIT / SELL LIMIT order at the given price."""
        mt5 = _mt5()
        if not self._connected:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "not_connected"
            )

        if order.direction == TradeDirection.BUY:
            order_type = _mt5_const("ORDER_TYPE_BUY_LIMIT")
        else:
            order_type = _mt5_const("ORDER_TYPE_SELL_LIMIT")

        request = {
            "action": _mt5_const("TRADE_ACTION_PENDING"),
            "symbol": order.symbol,
            "volume": order.volume,
            "type": order_type,
            "price": limit_price,
            "sl": order.stop_loss or 0.0,
            "tp": order.take_profit or 0.0,
            "deviation": self._deviation,
            "type_filling": _mt5_const("ORDER_FILLING_RETURN"),
            "type_time": _mt5_const("ORDER_TIME_GTC"),
            "magic": self._magic,
            "comment": order.comment or "adaptive_gold_trader",
        }
        result = mt5.order_send(request)
        if result is None:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "no_result"
            )
        status = self._retcode_to_status(result.retcode)
        # A successful TRADE_ACTION_PENDING returns TRADE_RETCODE_DONE (10009)
        # even though the order merely becomes *resting*. Report OPEN so callers
        # keep it in the pending book (and record its placement time) instead of
        # treating it as a filled position.
        if status == OrderStatus.FILLED:
            status = OrderStatus.OPEN
        return ExecutionResult(
            internal_id=order.internal_id,
            status=status,
            filled_volume=float(result.volume),
            avg_price=float(result.price),
            reason=getattr(result, "comment", None) or None,
            broker_ticket=str(result.order) if result.order else None,
        )

    def place_stop_order(
        self, order: OrderRequest, stop_price: float
    ) -> ExecutionResult:
        """Place a pending BUY STOP / SELL STOP order at the given trigger price.

        Used by the XAUUSD trend bot: the order carries a stop-loss only (no TP),
        so the trade exits exclusively through the trailing stop.
        """
        mt5 = _mt5()
        if not self._connected:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "not_connected"
            )

        if order.direction == TradeDirection.BUY:
            order_type = _mt5_const("ORDER_TYPE_BUY_STOP")
        else:
            order_type = _mt5_const("ORDER_TYPE_SELL_STOP")

        request = {
            "action": _mt5_const("TRADE_ACTION_PENDING"),
            "symbol": order.symbol,
            "volume": order.volume,
            "type": order_type,
            "price": stop_price,
            "sl": order.stop_loss or 0.0,
            "tp": 0.0,
            "deviation": self._deviation,
            "type_filling": _mt5_const("ORDER_FILLING_RETURN"),
            "type_time": _mt5_const("ORDER_TIME_GTC"),
            "magic": self._magic,
            "comment": order.comment or "adaptive_gold_trader",
        }
        result = mt5.order_send(request)
        if result is None:
            return ExecutionResult(
                order.internal_id, OrderStatus.REJECTED, 0.0, 0.0, "no_result"
            )
        status = self._retcode_to_status(result.retcode)
        # A resting pending order is reported as DONE by MT5; surface it as OPEN.
        if status == OrderStatus.FILLED:
            status = OrderStatus.OPEN
        return ExecutionResult(
            internal_id=order.internal_id,
            status=status,
            filled_volume=float(result.volume),
            avg_price=float(result.price),
            reason=getattr(result, "comment", None) or None,
            broker_ticket=str(result.order) if result.order else None,
        )

    @staticmethod
    def _retcode_to_status(retcode: int) -> OrderStatus:
        mt5 = _mt5()
        mapping = {
            getattr(mt5, "TRADE_RETCODE_DONE", 0): OrderStatus.FILLED,
            getattr(mt5, "TRADE_RETCODE_PLACED", 0): OrderStatus.OPEN,
            getattr(mt5, "TRADE_RETCODE_DONE_PARTIAL", 0): OrderStatus.PARTIALLY_FILLED,
            getattr(mt5, "TRADE_RETCODE_INVALID", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_INVALID_VOLUME", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_INVALID_PRICE", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_INVALID_STOPS", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_REJECTED", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_TIMEOUT", 0): OrderStatus.EXPIRED,
            getattr(mt5, "TRADE_RETCODE_NO_CONNECTION", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_NO_PRICE", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_INVALID_FILLING", 0): OrderStatus.REJECTED,
            getattr(mt5, "TRADE_RETCODE_CONNECTION_LOST", 0): OrderStatus.REJECTED,
        }
        return mapping.get(retcode, OrderStatus.REJECTED)

    # ------------------------------------------------------------------
    # Positions
    # ------------------------------------------------------------------
    def get_positions(self, symbol: str | None = None) -> list[dict[str, Any]]:
        mt5 = _mt5()
        positions = (
            mt5.positions_get(symbol=symbol) if symbol else mt5.positions_get()
        )
        if positions is None:
            return []
        return [p._asdict() if hasattr(p, "_asdict") else dict(p) for p in positions]

    def get_pending_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Return active pending orders (limit/stop) from MT5."""
        mt5 = _mt5()
        orders = mt5.orders_get(symbol=symbol) if symbol else mt5.orders_get()
        if orders is None:
            return []
        return [o._asdict() if hasattr(o, "_asdict") else dict(o) for o in orders]

    def modify_position(
        self, ticket: str | int, stop_loss: float | None, take_profit: float | None
    ) -> bool:
        mt5 = _mt5()
        request = {
            "action": _mt5_const("TRADE_ACTION_SLTP"),
            "position": int(ticket),
            "sl": stop_loss or 0.0,
            "tp": take_profit or 0.0,
        }
        result = mt5.order_send(request)
        return (
            result is not None
            and result.retcode == _mt5_const("TRADE_RETCODE_DONE")
        )

    def modify_order(
        self,
        ticket: str | int,
        *,
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        volume: float | None = None,
    ) -> bool:
        """Modify a pending order's price / SL / TP / volume."""
        mt5 = _mt5()
        request: dict[str, Any] = {
            "action": _mt5_const("TRADE_ACTION_MODIFY"),
            "order": int(ticket),
        }
        if price is not None:
            request["price"] = float(price)
        if stop_loss is not None:
            request["sl"] = float(stop_loss)
        if take_profit is not None:
            request["tp"] = float(take_profit)
        if volume is not None:
            request["volume"] = float(volume)
        try:
            result = mt5.order_send(request)
        except Exception as exc:
            self.last_order_error = (None, "exception: %s" % exc)
            return False
        if result is None:
            self.last_order_error = (None, "no result")
            return False
        self.last_order_error = (int(result.retcode), str(result.comment))
        return result.retcode == _mt5_const("TRADE_RETCODE_DONE")

    def cancel_order(self, ticket: str | int) -> bool:
        """Cancel a pending order by ticket."""
        mt5 = _mt5()
        request = {
            "action": _mt5_const("TRADE_ACTION_REMOVE"),
            "order": int(ticket),
        }
        try:
            result = mt5.order_send(request)
        except Exception:
            return False
        return (
            result is not None
            and result.retcode == _mt5_const("TRADE_RETCODE_DONE")
        )

    def close_position(self, ticket: str | int) -> bool:
        mt5 = _mt5()
        positions = mt5.positions_get(ticket=int(ticket))
        if not positions:
            return False

        pos = positions[0]
        tick = mt5.symbol_info_tick(pos.symbol)
        if tick is None:
            return False

        if pos.type == _mt5_const("POSITION_TYPE_BUY"):
            order_type = _mt5_const("ORDER_TYPE_SELL")
            price = tick.bid
        else:
            order_type = _mt5_const("ORDER_TYPE_BUY")
            price = tick.ask

        request = {
            "action": _mt5_const("TRADE_ACTION_DEAL"),
            "symbol": pos.symbol,
            "volume": pos.volume,
            "type": order_type,
            "position": int(ticket),
            "price": price,
            "deviation": self._deviation,
            "magic": self._magic,
            "type_filling": self._filling_for(pos.symbol),
            "comment": "adaptive_gold_trader_close",
        }
        result = mt5.order_send(request)
        ok = (
            result is not None
            and result.retcode == _mt5_const("TRADE_RETCODE_DONE")
        )
        if not ok:
            _LOG.warning(
                "close_position %s failed: retcode=%s comment=%s",
                ticket,
                getattr(result, "retcode", None) if result is not None else "none",
                getattr(result, "comment", None) if result is not None else "no result",
            )
        return ok

    def _filling_for(self, symbol: str):
        """Pick a filling mode the symbol actually supports (FOK/IOC/RETURN)."""
        mt5 = _mt5()
        info = mt5.symbol_info(symbol)
        mask = int(getattr(info, "filling_mode", 0) or 0) if info is not None else 0
        if mask & 2:  # SYMBOL_FILLING_IOC
            return _mt5_const("ORDER_FILLING_IOC")
        if mask & 1:  # SYMBOL_FILLING_FOK
            return _mt5_const("ORDER_FILLING_FOK")
        return _mt5_const("ORDER_FILLING_RETURN")

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------
    def get_history(self, days: int = 7) -> list[dict[str, Any]]:
        """Return recent deal history (closed trades) from MT5."""
        mt5 = _mt5()
        now_ts = int(time.time())
        start_ts = now_ts - (days * 86400)
        deals = mt5.history_deals_get(start_ts, now_ts)
        if deals is None:
            return []
        history: list[dict[str, Any]] = []
        for d in deals:
            dd = d._asdict() if hasattr(d, "_asdict") else dict(d)
            history.append(
                {
                    "ticket": str(dd.get("ticket", "")),
                    "position_id": str(dd.get("position_id", "")),
                    "symbol": str(dd.get("symbol", "")),
                    "type": int(dd.get("type", 0)),
                    "entry": int(dd.get("entry", 0)),
                    "volume": float(dd.get("volume", 0.0)),
                    "price": float(dd.get("price", 0.0)),
                    "pnl": float(dd.get("profit", 0.0)),
                    "profit": float(dd.get("profit", 0.0)),
                    "commission": float(dd.get("commission", 0.0)),
                    "swap": float(dd.get("swap", 0.0)),
                    "time": datetime.fromtimestamp(
                        int(dd.get("time", 0)), tz=UTC
                    ).isoformat()
                    if dd.get("time")
                    else None,
                    "comment": str(dd.get("comment", "")),
                }
            )
        return history

    def get_position_deals(self, position_id: int, days: int = 7) -> list[dict[str, Any]]:
        """Return all deals (entry + exit) belonging to a closed position."""
        mt5 = _mt5()
        now_ts = int(time.time())
        # Widen the upper bound: the MT5 server clock can run ahead of local time.
        deals = mt5.history_deals_get(now_ts - days * 86400, now_ts + 12 * 3600)
        if not deals:
            return []
        result: list[dict[str, Any]] = []
        for d in deals:
            dd = d._asdict() if hasattr(d, "_asdict") else dict(d)
            if int(dd.get("position_id", 0)) == int(position_id):
                result.append(dd)
        return result