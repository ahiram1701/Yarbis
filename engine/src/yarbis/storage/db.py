"""Base de datos SQLite: migraciones con copia de seguridad previa."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _alembic_config(db_path: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def current_revision(db_path: Path) -> str | None:
    if not db_path.exists():
        return None
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def head_revision() -> str | None:
    return ScriptDirectory.from_config(_alembic_config(Path("unused.db"))).get_current_head()


def backup_database(db_path: Path, backups_dir: Path) -> Path:
    """Copia consistente con `VACUUM INTO` (funciona con la base en uso)."""
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = backups_dir / f"{db_path.stem}-{stamp}.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute("VACUUM INTO ?", (str(target),))
    return target


def migrate(db_path: Path, *, backups_dir: Path | None = None) -> Path | None:
    """Lleva la base a la ultima revision. Devuelve la copia de seguridad si la hubo."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    current = current_revision(db_path)
    head = head_revision()
    if current == head:
        return None
    backup = None
    if current is not None and backups_dir is not None:
        backup = backup_database(db_path, backups_dir)
    command.upgrade(_alembic_config(db_path), "head")
    return backup


def _enable_sqlite_pragmas(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


def create_engine_for(db_path: Path) -> AsyncEngine:
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    _enable_sqlite_pragmas(engine.sync_engine)
    return engine
