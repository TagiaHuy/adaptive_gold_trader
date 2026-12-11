"""Structured logging, log rotation and critical-error notifications.

Provides a JSON formatter, application/module loggers, rotating file logging,
a critical-notifier hook and helpers for logging errors with context and
rejected trades with explicit reasons.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
import sys
from typing import Any

from app.core.exceptions import AppError

_RESERVED: frozenset[str] = frozenset(
    {
        "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
        "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
        "created", "msecs", "relativeCreated", "thread", "threadName",
        "processName", "process", "taskName", "message", "asctime",
    }
)


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON (structured logging)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in _RESERVED or key.startswith("_"):
                continue
            try:
                json.dumps(value)
                payload[key] = value
            except (TypeError, ValueError):
                payload[key] = str(value)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class CriticalNotifier:
    """Invokes registered callbacks on CRITICAL log records."""

    def __init__(self) -> None:
        self._callbacks: list[Callable[[dict[str, Any]], None]] = []
        self.last: dict[str, Any] | None = None

    def add_callback(self, callback: Callable[[dict[str, Any]], None]) -> None:
        self._callbacks.append(callback)

    def notify(self, payload: dict[str, Any]) -> None:
        self.last = payload
        for callback in self._callbacks:
            callback(payload)


class CriticalNotificationHandler(logging.Handler):
    """Routes CRITICAL records to a CriticalNotifier."""

    def __init__(self, notifier: CriticalNotifier) -> None:
        super().__init__(level=logging.CRITICAL)
        self.notifier = notifier

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.notifier.notify(
                {"level": record.levelname, "logger": record.name,
                 "message": record.getMessage()}
            )
        except Exception:  # never let notification errors break logging
            self.handleError(record)


def configure_logging(
    level: str = "INFO",
    *,
    log_file: str | None = None,
    add_stream: bool = True,
    rotation_when: str = "midnight",
    retention_days: int = 30,
    notifier: CriticalNotifier | None = None,
) -> logging.Logger:
    """Configure the root logger with structured handlers (idempotent)."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    formatter = JsonFormatter()
    if log_file is not None:
        Path(log_file).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        file_handler = TimedRotatingFileHandler(
            log_file, when=rotation_when, backupCount=retention_days, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    if add_stream:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)

    if notifier is not None:
        root.addHandler(CriticalNotificationHandler(notifier))

    return root


def get_logger(name: str) -> logging.Logger:
    """Return a module-specific logger."""
    return logging.getLogger(name)


def log_error(logger: logging.Logger, error: AppError) -> None:
    """Log an AppError with its structured context."""
    logger.error(
        error.message,
        extra={
            "code": error.code,
            "error_type": type(error).__name__,
            "context": dict(error.context),
        },
    )


def log_rejected_trade(
    logger: logging.Logger,
    symbol: str,
    direction: Any,
    reasons: list[str],
) -> None:
    """Log a rejected trade together with its reasons."""
    logger.warning(
        "trade rejected",
        extra={
            "event": "trade_rejected",
            "symbol": symbol,
            "direction": str(direction),
            "reasons": list(reasons),
        },
    )
