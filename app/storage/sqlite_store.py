"""Zero-config SQLite metrics store (default backend)."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any

from app.storage.base import (
    MetricsStore,
    RequestRecord,
    bucket_timeseries,
    summarize_records,
    summarize_routing,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS request_logs (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    selected_model TEXT NOT NULL,
    task_type TEXT,
    route_reason TEXT NOT NULL,
    fallback_used INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    latency_ms REAL NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    schema_valid INTEGER,
    tool_calls_count INTEGER NOT NULL DEFAULT 0,
    prompt_preview TEXT NOT NULL DEFAULT '',
    error_message TEXT
);
CREATE INDEX IF NOT EXISTS idx_logs_ts ON request_logs (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_logs_model ON request_logs (selected_model);
"""


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["fallback_used"] = bool(data["fallback_used"])
    if data["schema_valid"] is not None:
        data["schema_valid"] = bool(data["schema_valid"])
    return data


class SQLiteStore(MetricsStore):
    name = "sqlite"

    def __init__(self, path: str = "./data/metrics.db") -> None:
        self.path = path
        self._conn: sqlite3.Connection | None = None
        self._lock = Lock()

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    def _connect_sync(self) -> None:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(_SCHEMA_SQL)
        conn.commit()
        with self._lock:
            self._conn = conn

    async def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    async def is_connected(self) -> bool:
        return self._conn is not None

    async def record_request(self, record: RequestRecord) -> None:
        await asyncio.to_thread(self._insert_sync, record)

    def _insert_sync(self, record: RequestRecord) -> None:
        with self._lock:
            if self._conn is None:
                raise RuntimeError("SQLiteStore is not connected")
            self._conn.execute(
                """
                INSERT INTO request_logs (
                    id, timestamp, endpoint, requested_model, selected_model,
                    task_type, route_reason, fallback_used, status, latency_ms,
                    prompt_tokens, completion_tokens, total_tokens,
                    schema_valid, tool_calls_count, prompt_preview, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.timestamp.astimezone(UTC).isoformat(),
                    record.endpoint,
                    record.requested_model,
                    record.selected_model,
                    record.task_type,
                    record.route_reason,
                    int(record.fallback_used),
                    record.status,
                    round(record.latency_ms, 2),
                    record.prompt_tokens,
                    record.completion_tokens,
                    record.total_tokens,
                    None if record.schema_valid is None else int(record.schema_valid),
                    record.tool_calls_count,
                    record.prompt_preview[:240],
                    record.error_message,
                ),
            )
            self._conn.commit()

    async def get_logs(
        self,
        *,
        limit: int = 50,
        model: str | None = None,
        endpoint: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._query_logs_sync, limit, model, endpoint, status)

    def _query_logs_sync(
        self, limit: int, model: str | None, endpoint: str | None, status: str | None
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if model:
            clauses.append("selected_model = ?")
            params.append(model)
        if endpoint:
            clauses.append("endpoint = ?")
            params.append(endpoint)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM request_logs {where} ORDER BY timestamp DESC LIMIT ?"
        params.append(max(1, min(limit, 500)))
        with self._lock:
            if self._conn is None:
                return []
            rows = self._conn.execute(sql, params).fetchall()
        return [_row_to_dict(row) for row in rows]

    def _since_rows_sync(self, hours: int) -> list[dict[str, Any]]:
        cutoff = (datetime.now(UTC) - timedelta(hours=max(1, hours))).isoformat()
        with self._lock:
            if self._conn is None:
                return []
            rows = self._conn.execute(
                "SELECT * FROM request_logs WHERE timestamp >= ? ORDER BY timestamp ASC",
                (cutoff,),
            ).fetchall()
        return [_row_to_dict(row) for row in rows]

    async def get_summary(self, hours: int = 24) -> dict[str, Any]:
        rows = await asyncio.to_thread(self._since_rows_sync, hours)
        return summarize_records(rows, backend=self.name)

    async def get_timeseries(self, hours: int = 24, bucket_minutes: int = 5) -> list[dict[str, Any]]:
        rows = await asyncio.to_thread(self._since_rows_sync, hours)
        return bucket_timeseries(rows, bucket_minutes=bucket_minutes)

    async def get_router_stats(self, hours: int = 24) -> dict[str, Any]:
        rows = await asyncio.to_thread(self._since_rows_sync, hours)
        return summarize_routing(rows)

    async def clear_logs(self) -> int:
        return await asyncio.to_thread(self._clear_sync)

    def _clear_sync(self) -> int:
        with self._lock:
            if self._conn is None:
                return 0
            cur = self._conn.execute("DELETE FROM request_logs")
            self._conn.commit()
            return cur.rowcount
