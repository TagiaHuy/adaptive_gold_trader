"""Broker package.

Exports the abstract :class:`BaseBroker` interface and the
:class:`MT5Adapter` MetaTrader 5 implementation.
"""

from app.broker.base_broker import BaseBroker
from app.broker.mt5_adapter import MT5Adapter

__all__ = ["BaseBroker", "MT5Adapter"]
