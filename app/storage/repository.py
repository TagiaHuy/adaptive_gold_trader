"""Repositories - persistence for trades, risk decisions and weights."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.models import RiskDecision, TradeRecord
from app.storage.database import Database
from app.storage.models import RiskDecisionRow, StrategyWeightRow, TradeRow


class TradeRepository:
    """Persists and queries trade records."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, trade: TradeRecord) -> int:
        with self._db.session() as session:
            row = TradeRow(
                symbol=trade.symbol,
                direction=trade.direction.value,
                volume=trade.volume,
                entry_price=trade.open_price,
                exit_price=trade.close_price,
                stop_loss=trade.stop_loss,
                take_profit=trade.take_profit,
                open_time=trade.open_time,
                close_time=trade.close_time,
                pnl=trade.profit,
                commission=trade.commission,
                swap=trade.swap,
                strategy=trade.strategy_name,
            )
            session.add(row)
            session.flush()
            return int(row.id)

    def count(self) -> int:
        with self._db.session() as session:
            return session.query(TradeRow).count()


class RiskDecisionRepository:
    """Persists and queries risk decisions (approvals and rejections)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, decision: RiskDecision) -> int:
        with self._db.session() as session:
            row = RiskDecisionRow(
                symbol=decision.symbol,
                direction=decision.direction.value,
                requested_volume=decision.requested_volume,
                approved_volume=decision.approved_volume,
                risk_amount=decision.risk_amount,
                risk_percent=decision.risk_percent,
                approved=decision.approved,
                rejection_reason=decision.rejection_reason,
                checks_passed=list(decision.checks_passed),
                checks_failed=list(decision.checks_failed),
                created_at=decision.timestamp,
            )
            session.add(row)
            session.flush()
            return int(row.id)

    def count(self) -> int:
        with self._db.session() as session:
            return session.query(RiskDecisionRow).count()

    def rejected_count(self) -> int:
        with self._db.session() as session:
            return session.query(RiskDecisionRow).filter_by(approved=False).count()


class StrategyWeightRepository:
    """Persists current strategy weights (upsert semantics)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def set_weights(self, weights: dict[str, float]) -> None:
        now = datetime.now(UTC)
        with self._db.session() as session:
            for name, weight in weights.items():
                row = session.query(StrategyWeightRow).filter_by(strategy=name).first()
                if row is None:
                    session.add(StrategyWeightRow(strategy=name, weight=weight,
                                                  updated_at=now))
                else:
                    row.weight = weight
                    row.updated_at = now

    def get_weights(self) -> dict[str, float]:
        with self._db.session() as session:
            rows = session.query(StrategyWeightRow).all()
            return {r.strategy: r.weight for r in rows}
