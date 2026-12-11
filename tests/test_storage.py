"""Unit tests: database persistence, recovery and transaction handling."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.models import RiskDecision, TradeDirection, TradeRecord
from app.storage.database import Database
from app.storage.models import SchemaVersionRow, TradeRow
from app.storage.repository import (
    RiskDecisionRepository,
    StrategyWeightRepository,
    TradeRepository,
)


def _url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test.db'}"


def _trade() -> TradeRecord:
    return TradeRecord(
        symbol="XAUUSD", direction=TradeDirection.BUY, volume=0.05,
        open_price=2300.0, open_time=datetime.now(UTC), profit=5.0,
    )


def test_persistence_and_recovery(tmp_path: Path) -> None:
    url = _url(tmp_path)
    db = Database(url)
    db.init_schema()
    assert db.health_check()

    TradeRepository(db).add(_trade())
    TradeRepository(db).add(_trade())
    risk = RiskDecisionRepository(db)
    risk.add(RiskDecision(
        approved=True, symbol="XAUUSD", direction=TradeDirection.BUY,
        requested_volume=0.05, approved_volume=0.05, risk_amount=25.0,
        risk_percent=0.25,
    ))
    risk.add(RiskDecision(
        approved=False, symbol="XAUUSD", direction=TradeDirection.BUY,
        requested_volume=0.05, approved_volume=0.0, risk_amount=0.0,
        risk_percent=0.0, rejection_reason="abnormal_spread",
    ))
    StrategyWeightRepository(db).set_weights({"A": 0.6, "B": 0.4})
    db.dispose()

    # Recovery: reopen same file, init idempotent, data persists.
    db2 = Database(url)
    db2.init_schema()
    assert TradeRepository(db2).count() == 2
    assert RiskDecisionRepository(db2).rejected_count() == 1
    weights = StrategyWeightRepository(db2).get_weights()
    assert weights["A"] == pytest.approx(0.6)
    with db2.session() as session:
        assert session.query(SchemaVersionRow).count() >= 1
    db2.dispose()


def test_transaction_rollback(tmp_path: Path) -> None:
    db = Database(_url(tmp_path))
    db.init_schema()
    try:
        with db.session() as session:
            session.add(TradeRow(
                symbol="XAUUSD", direction="buy", volume=0.05,
                entry_price=2300.0, open_time=datetime.now(UTC),
            ))
            raise RuntimeError("boom")  # noqa: TRY301
    except RuntimeError:
        pass
    assert TradeRepository(db).count() == 0
    db.dispose()
