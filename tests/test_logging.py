"""Unit tests: structured logging, exceptions, notifications, rejected trades."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.core.exceptions import (
    AppError,
    RejectedTradeError,
    RiskError,
)
from app.core.logging import (
    CriticalNotifier,
    configure_logging,
    get_logger,
    log_error,
    log_rejected_trade,
)


def _last_json(path: Path) -> dict:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return json.loads(lines[-1])


def test_exception_hierarchy_and_context() -> None:
    err = RiskError("bad risk", symbol="XAUUSD")
    assert isinstance(err, AppError)
    assert err.code == "risk_error"
    assert err.context["symbol"] == "XAUUSD"
    data = err.to_dict()
    assert data["type"] == "RiskError" and data["context"]["symbol"] == "XAUUSD"

    rejected = RejectedTradeError(["abnormal_spread"], symbol="XAUUSD")
    assert isinstance(rejected, RiskError)
    assert rejected.context["reasons"] == ["abnormal_spread"]


def test_structured_json_logging(tmp_path: Path) -> None:
    log_file = tmp_path / "app.log"
    configure_logging(level="INFO", log_file=str(log_file), add_stream=False)
    logger = get_logger("test.app")
    assert isinstance(logger, logging.Logger)
    logger.info("hello", extra={"symbol": "XAUUSD"})
    record = _last_json(log_file)
    assert record["message"] == "hello"
    assert record["level"] == "INFO"
    assert record["symbol"] == "XAUUSD"
    assert "timestamp" in record


def test_critical_notification(tmp_path: Path) -> None:
    notifier = CriticalNotifier()
    received: list[dict] = []
    notifier.add_callback(received.append)
    configure_logging(level="INFO", log_file=str(tmp_path / "c.log"),
                      add_stream=False, notifier=notifier)
    get_logger("test.crit").critical("boom")
    assert received and received[0]["message"] == "boom"
    assert notifier.last is not None


def test_log_error_includes_context(tmp_path: Path) -> None:
    log_file = tmp_path / "e.log"
    configure_logging(level="INFO", log_file=str(log_file), add_stream=False)
    log_error(get_logger("test.err"), RiskError("nope", symbol="X"))
    record = _last_json(log_file)
    assert record["code"] == "risk_error"
    assert record["error_type"] == "RiskError"
    assert record["context"]["symbol"] == "X"


def test_rejected_trade_logged_with_reasons(tmp_path: Path) -> None:
    log_file = tmp_path / "r.log"
    configure_logging(level="INFO", log_file=str(log_file), add_stream=False)
    log_rejected_trade(get_logger("test.rej"), "XAUUSD", "buy", ["abnormal_spread"])
    record = _last_json(log_file)
    assert record["event"] == "trade_rejected"
    assert record["symbol"] == "XAUUSD"
    assert record["reasons"] == ["abnormal_spread"]
