"""Small SQLite repository for asynchronous scan jobs and their results."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStore:
    """Store scan status, progress and final JSON in a local SQLite database."""

    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=15000")
        return connection

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    target_url TEXT NOT NULL,
                    settings_json TEXT NOT NULL,
                    progress_json TEXT NOT NULL DEFAULT '{}',
                    result_json TEXT,
                    error TEXT
                )
            """)

    def create(self, run_id: str, target_url: str, run_settings: dict[str, Any]) -> None:
        now = _now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO runs (id,status,created_at,updated_at,target_url,settings_json) VALUES (?,?,?,?,?,?)",
                (run_id, "QUEUED", now, now, target_url, json.dumps(run_settings, ensure_ascii=False)),
            )

    def update(self, run_id: str, *, status: str | None = None, progress: dict[str, Any] | None = None,
               result: dict[str, Any] | None = None, error: str | None = None) -> None:
        fields = ["updated_at=?"]
        values: list[Any] = [_now()]
        if status is not None:
            fields.append("status=?")
            values.append(status)
        if progress is not None:
            fields.append("progress_json=?")
            values.append(json.dumps(progress, ensure_ascii=False))
        if result is not None:
            fields.append("result_json=?")
            values.append(json.dumps(result, ensure_ascii=False))
        if error is not None:
            fields.append("error=?")
            values.append(error[:1000])
        values.append(run_id)
        with self._connect() as connection:
            connection.execute(f"UPDATE runs SET {', '.join(fields)} WHERE id=?", values)

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return self._decode(row) if row else None

    def list(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode(row, include_result=False) for row in rows]

    @staticmethod
    def _decode(row: sqlite3.Row, include_result: bool = True) -> dict[str, Any]:
        result = {
            "id": row["id"], "status": row["status"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "target_url": row["target_url"],
            "settings": json.loads(row["settings_json"]), "progress": json.loads(row["progress_json"]),
            "error": row["error"],
        }
        if row["result_json"]:
            report = json.loads(row["result_json"])
            pages = report.get("crawl", {}).get("pages", [])
            root_state = (pages[0].get("classification") or {}).get("state") if pages else None
            analysis_status = report.get("analysis_status") or (
                "BLOCKED" if root_state in {"blocked", "insufficient_evidence"} else row["status"]
            )
            result["analysis_status"] = analysis_status
            if include_result:
                report.setdefault("analysis_status", analysis_status)
                result["result"] = report
        return result
