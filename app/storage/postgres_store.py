"""Optional PostgreSQL / TimescaleDB metrics store (requires `psycopg[binary]`)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.storage.base import (
    MetricsStore,
    RequestRecord,
    bucket_timeseries,
    summarize_records,
    summarize_routing,
)

logger = logging.getLogger(__name__)

_COLUMNS = [
    "id",
    "timestamp",
    "endpoint",
    "requested_model",
    "selected_model",
    "task_type",
    "route_reason",
    "fallback_used",
    "status",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "schema_valid",
    "tool_calls_count",
    "prompt_preview",
    "error_message",
]


class PostgresStore(MetricsStore):
    name = "postgres"

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self._connected = False

    def _open(self) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(self.dsn, row_factory=dict_row, autocommit=True)

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    def _connect_sync(self) -> None:
        with self._open() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS request_logs (
                    id TEXT NOT NULL,
                    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    endpoint TEXT NOT NULL,
                    requested_model TEXT NOT NULL,
                    selected_model TEXT NOT NULL,
                    task_type TEXT,
                    route_reason TEXT NOT NULL,
                    fallback_used BOOLEAN NOT NULL DEFAULT FALSE,
                    status TEXT NOT NULL,
                    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    schema_valid BOOLEAN,
                    tool_calls_count INTEGER NOT NULL DEFAULT 0,
                    prompt_preview TEXT NOT NULL DEFAULT '',
                    error_message TEXT
                )
                """
            )
            # Enable TimescaleDB hypertable if extension is available
            try:
                conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
                conn.execute("SELECT create_hypertable('request_logs', 'timestamp', if_not_exists => TRUE)")
            except Exception as exc:  # noqa: BLE001 — TimescaleDB is optional on plain Postgres
                logger.debug("TimescaleDB extension unavailable; using standard table: %s", exc)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_request_logs_model_ts ON request_logs (selected_model, timestamp DESC)"
            )
        self._connected = True

    async def close(self) -> None:
        self._connected = False

    async def is_connected(self) -> bool:
        if not self._connected:
            return False
        try:
            def _ping() -> None:
                with self._open() as conn:
                    conn.execute("SELECT 1")

            await asyncio.to_thread(_ping)
            return True
        except Exception:  # noqa: BLE001 — health ping must return bool on any DB failure
            return False

    async def record_request(self, record: RequestRecord) -> None:
        def _insert() -> None:
            with self._open() as conn:
                conn.execute(
                    """
                    INSERT INTO request_logs (
                        id, timestamp, endpoint, requested_model, selected_model,
                        task_type, route_reason, fallback_used, status, latency_ms,
                        prompt_tokens, completion_tokens, total_tokens,
                        schema_valid, tool_calls_count, prompt_preview, error_message
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        record.id,
                        record.timestamp.astimezone(UTC),
                        record.endpoint,
                        record.requested_model,
                        record.selected_model,
                        record.task_type,
                        record.route_reason,
                        record.fallback_used,
                        record.status,
                        round(record.latency_ms, 2),
                        record.prompt_tokens,
                        record.completion_tokens,
                        record.total_tokens,
                        record.schema_valid,
                        record.tool_calls_count,
                        record.prompt_preview[:240],
                        record.error_message,
                    ),
                )

        await asyncio.to_thread(_insert)

    def _normalize_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for row in rows:
            ts = row.get("timestamp")
            if isinstance(ts, datetime):
                row["timestamp"] = ts.astimezone(UTC).isoformat()
        return rows

    async def get_logs(
        self,
        *,
        limit: int = 50,
        model: str | None = None,
        endpoint: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        def _query() -> list[dict[str, Any]]:
            clauses: list[str] = []
            params: list[Any] = []
            if model:
                clauses.append("selected_model = %s")
                params.append(model)
            if endpoint:
                clauses.append("endpoint = %s")
                params.append(endpoint)
            if status:
                clauses.append("status = %s")
                params.append(status)
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(max(1, min(limit, 500)))
            sql = f"SELECT {', '.join(_COLUMNS)} FROM request_logs {where} ORDER BY timestamp DESC LIMIT %s"
            with self._open() as conn:
                return list(conn.execute(sql, params).fetchall())

        return self._normalize_rows(await asyncio.to_thread(_query))

    async def _since_rows(self, hours: int) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(hours=max(1, hours))

        def _query() -> list[dict[str, Any]]:
            sql = f"SELECT {', '.join(_COLUMNS)} FROM request_logs WHERE timestamp >= %s ORDER BY timestamp ASC"
            with self._open() as conn:
                return list(conn.execute(sql, (cutoff,)).fetchall())

        return self._normalize_rows(await asyncio.to_thread(_query))

    async def get_summary(self, hours: int = 24) -> dict[str, Any]:
        return summarize_records(await self._since_rows(hours), backend=self.name)

    async def get_timeseries(self, hours: int = 24, bucket_minutes: int = 5) -> list[dict[str, Any]]:
        return bucket_timeseries(await self._since_rows(hours), bucket_minutes=bucket_minutes)

    async def get_router_stats(self, hours: int = 24) -> dict[str, Any]:
        return summarize_routing(await self._since_rows(hours))

    async def clear_logs(self) -> int:
        def _clear() -> int:
            with self._open() as conn:
                cur = conn.execute("DELETE FROM request_logs")
                return int(cur.rowcount or 0)

        return await asyncio.to_thread(_clear)
