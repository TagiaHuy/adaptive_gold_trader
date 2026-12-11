"""Exception hierarchy with structured error context.

All application errors derive from ``AppError`` and carry a structured
``context`` dict (plus a stable ``code``) so they can be logged/audited.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base application error carrying structured context."""

    code: str = "app_error"

    def __init__(self, message: str = "", **context: Any) -> None:
        self.message = message or self.code
        self.context: dict[str, Any] = dict(context)
        super().__init__(self.message)

    def add_context(self, **context: Any) -> AppError:
        self.context.update(context)
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": type(self).__name__,
            "code": self.code,
            "message": self.message,
            "context": dict(self.context),
        }


class ConfigurationError(AppError):
    code = "configuration_error"


class BrokerError(AppError):
    code = "broker_error"


class MarketDataError(AppError):
    code = "market_data_error"


class StrategyError(AppError):
    code = "strategy_error"


class RiskError(AppError):
    code = "risk_error"


class ExecutionError(AppError):
    code = "execution_error"


class StorageError(AppError):
    code = "storage_error"


class RejectedTradeError(RiskError):
    """Raised/logged when a trade is rejected with explicit reasons."""

    code = "rejected_trade"

    def __init__(self, reasons: list[str], **context: Any) -> None:
        super().__init__("trade rejected", reasons=list(reasons), **context)
