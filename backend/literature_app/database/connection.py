from __future__ import annotations
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
import uuid

SCHEMA_VERSION = 2
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "database" / "schema.sql"
# schema.sql is the complete, idempotent target schema (CREATE ... IF NOT
# EXISTS only). Every migration step so far only adds objects, so applying it
# inside one transaction upgrades schema 0 and 1 alike without touching rows:
#   1: adopted base schema
#   2: project-specific manual highlights (table `highlights`)


def statements(script: str) -> list[str]:
    """Split a DDL script into complete statements so they can run inside one
    explicit transaction (executescript would commit an open transaction)."""
    result, buffer = [], ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement and not statement.upper().startswith("PRAGMA"):
                result.append(statement)
            buffer = ""
    if buffer.strip():
        raise ValueError("schema 腳本含不完整的 SQL 敘述")
    return result


def backup_database(db_path: Path, label: str) -> Path:
    """A consistent copy made with the SQLite backup API and verified before
    any schema change is attempted.

    It reads through its own connection: the migrating connection already
    holds the write lock (nothing written yet), and a backup from that same
    connection would retry forever. A separate reader sees exactly the
    committed pre-migration state."""
    backups = db_path.parent / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%fZ")
    backup = backups / (label + "_" + stamp + "_" + uuid.uuid4().hex[:8] + ".sqlite3")
    source = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    destination = sqlite3.connect(backup)
    try:
        source.backup(destination)
        if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("遷移前備份完整性檢查失敗；未變更資料庫")
    finally:
        destination.close()
        source.close()
    return backup


def migrate(connection: sqlite3.Connection, db_path: Path) -> None:
    """Bring the database to SCHEMA_VERSION in a single write transaction.

    The version is read again after the write lock is held, so a concurrent
    process cannot migrate twice. A failure rolls back every DDL statement and
    the version number together; the backup stays as an extra safeguard.
    """
    previous = connection.isolation_level
    connection.isolation_level = None  # explicit BEGIN/COMMIT below
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            if current > SCHEMA_VERSION:
                raise ValueError(f"資料庫 schema {current} 比功能包支援的 {SCHEMA_VERSION} 新；未執行降版")
            if current == SCHEMA_VERSION:
                connection.execute("COMMIT")
                return
            has_tables = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()
            if has_tables:
                backup_database(db_path, f"pre_schema_{current + 1}")
            for statement in statements(SCHEMA_PATH.read_text(encoding="utf-8")):
                connection.execute(statement)
            if connection.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("遷移後外鍵檢查失敗；已回復")
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
    finally:
        connection.isolation_level = previous


def initialize_database(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        current = connection.execute("PRAGMA user_version").fetchone()[0]
        if current > SCHEMA_VERSION:
            raise ValueError(f"資料庫 schema {current} 比功能包支援的 {SCHEMA_VERSION} 新；未執行降版")
        connection.execute("PRAGMA journal_mode = WAL")
        if current < SCHEMA_VERSION:
            migrate(connection, db_path)
    except Exception:
        connection.close()
        raise
    return connection
