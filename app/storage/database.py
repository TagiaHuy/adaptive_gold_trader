"""Database - Engine, session lifecycle, schema init and transactions."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.storage.models import Base, SchemaVersionRow

SCHEMA_VERSION = 1


class Database:
    """Owns a SQLAlchemy engine and manages sessions/transactions."""

    def __init__(self, url: str = "sqlite:///./data/adaptive_gold_trader.db",
                 echo: bool = False) -> None:
        is_sqlite = url.startswith("sqlite")
        self._ensure_sqlite_dir(url)
        connect_args = {"check_same_thread": False} if is_sqlite else {}
        self.engine: Engine = create_engine(
            url, echo=echo, future=True, connect_args=connect_args
        )
        self._session_factory = sessionmaker(
            bind=self.engine, expire_on_commit=False, future=True
        )

    @staticmethod
    def _ensure_sqlite_dir(url: str) -> None:
        prefix = "sqlite:///"
        if not url.startswith(prefix) or url.endswith(":memory:"):
            return
        path = url[len(prefix):]
        if path and path not in {":memory:"}:
            Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

    def init_schema(self) -> None:
        """Create all tables and record the schema version (idempotent)."""
        Base.metadata.create_all(self.engine)
        with self.session() as session:
            exists = session.query(SchemaVersionRow).first()
            if exists is None:
                session.add(
                    SchemaVersionRow(version=SCHEMA_VERSION,
                                     applied_at=datetime.now(UTC))
                )

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Provide a transactional session (commit on success, rollback on error)."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def health_check(self) -> bool:
        """Return True if the database is reachable."""
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    def dispose(self) -> None:
        """Release the engine's connection pool."""
        self.engine.dispose()
