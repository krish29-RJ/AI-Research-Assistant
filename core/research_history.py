"""Persistent, local SQLite storage for completed research reports."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
import uuid
from pathlib import Path
from typing import Any, Iterator

from .schemas import ResearchReport
from .runtime.paths import PROJECT_ROOT, get_data_path
from research_tools.paths import restrict_private_permissions


class ResearchHistoryStore:
    """Stores complete report snapshots locally; no report data leaves the machine."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        configured_path = db_path or os.getenv("RESEARCH_HISTORY_DB") or None
        if configured_path is None:
            self.db_path = get_data_path("research_history.sqlite3")
        else:
            candidate = Path(configured_path).expanduser()
            self.db_path = candidate if candidate.is_absolute() else PROJECT_ROOT / candidate
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        restrict_private_permissions(self.db_path.parent, is_dir=True)
        self._initialize()
        self._restrict_db_files()

    def _restrict_db_files(self) -> None:
        restrict_private_permissions(self.db_path, is_dir=False)
        for suffix in ("-wal", "-shm", "-journal"):
            sibling = Path(f"{self.db_path}{suffix}")
            if sibling.exists():
                restrict_private_permissions(sibling, is_dir=False)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS research_history (
                    id TEXT PRIMARY KEY,
                    query TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    report_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_research_history_created_at "
                "ON research_history(created_at DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_research_history_query "
                "ON research_history(query COLLATE NOCASE)"
            )

    def save(self, report: ResearchReport) -> str:
        """Save a full report and attach its stable history identifier."""
        report_id = uuid.uuid4().hex
        report.history_id = report_id
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO research_history
                    (id, query, mode, status, created_at, report_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    report.query,
                    report.mode.value,
                    report.status,
                    report.created_at,
                    report.model_dump_json(),
                ),
            )
        self._restrict_db_files()
        return report_id

    def list_reports(self, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
        """Return lightweight metadata for the newest reports, optionally filtered."""
        bounded_limit = max(1, min(int(limit), 100))
        search = query.strip()
        with self._connection() as connection:
            if search:
                rows = connection.execute(
                    """
                    SELECT id, query, mode, status, created_at
                    FROM research_history
                    WHERE query LIKE ? ESCAPE '\\' COLLATE NOCASE
                    ORDER BY created_at DESC, rowid DESC LIMIT ?
                    """,
                    (self._like_pattern(search), bounded_limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT id, query, mode, status, created_at
                    FROM research_history
                    ORDER BY created_at DESC, rowid DESC LIMIT ?
                    """,
                    (bounded_limit,),
                ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _like_pattern(value: str) -> str:
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped}%"

    def get(self, report_id: str) -> ResearchReport | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT report_json FROM research_history WHERE id = ?", (report_id,)
            ).fetchone()
        if row is None:
            return None
        report = ResearchReport.model_validate_json(row["report_json"])
        report.history_id = report_id
        return report

    def delete(self, report_id: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM research_history WHERE id = ?", (report_id,)
            )
        return cursor.rowcount > 0
