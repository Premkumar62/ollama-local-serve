"""Optional ClickHouse metrics store (requires `clickhouse-connect`)."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from app.storage.base import (
    MetricsStore,
    RequestRecord,
    bucket_timeseries,
    summarize_records,
    summarize_routing,
)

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


class ClickHouseStore(MetricsStore):
    name = "clickhouse"

    def __init__(
        self,
        *,
        host: str = "localhost",
        port: int = 8123,
        database: str = "ollama_metrics",
        user: str = "default",
        password: str = "",
    ) -> None:
        self.host = host
        self.port = port
        self.database = database
        self.user = user
        self.password = password
        self._client: Any = None

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    def _connect_sync(self) -> None:
        import clickhouse_connect

        client = clickhouse_connect.get_client(
            host=self.host,
            port=self.port,
            database=self.database,
            username=self.user,
            password=self.password,
        )
        client.command(
            """
            CREATE TABLE IF NOT EXISTS request_logs (
                id String,
                timestamp DateTime64(3, 'UTC'),
                endpoint LowCardinality(String),
                requested_model String,
                selected_model String,
                task_type Nullable(String),
                route_reason LowCardinality(String),
                fallback_used UInt8,
                status LowCardinality(String),
                latency_ms Float64,
                prompt_tokens UInt32,
                completion_tokens UInt32,
                total_tokens UInt32,
                schema_valid Nullable(UInt8),
                tool_calls_count UInt16,
                prompt_preview String,
                error_message Nullable(String)
            )
            ENGINE = MergeTree()
            ORDER BY (timestamp, selected_model)
            TTL toDateTime(timestamp) + INTERVAL 30 DAY
            """
        )
        self._client = client

    async def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    async def is_connected(self) -> bool:
        if self._client is None:
            return False
        try:
            await asyncio.to_thread(self._client.command, "SELECT 1")
            return True
        except Exception:  # noqa: BLE001 — health ping must return bool on any DB failure
            return False

    async def record_request(self, record: RequestRecord) -> None:
        row = [
            record.id,
            record.timestamp.astimezone(UTC),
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
        ]
        await asyncio.to_thread(self._client.insert, "request_logs", [row], column_names=_COLUMNS)

    def _rows_to_dicts(self, result: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for raw in result.result_rows:
            d = dict(zip(_COLUMNS, raw, strict=False))
            d["timestamp"] = d["timestamp"].astimezone(UTC).isoformat() if isinstance(d["timestamp"], datetime) else str(d["timestamp"])
            d["fallback_used"] = bool(d["fallback_used"])
            if d["schema_valid"] is not None:
                d["schema_valid"] = bool(d["schema_valid"])
            rows.append(d)
        return rows

    async def get_logs(
        self,
        *,
        limit: int = 50,
        model: str | None = None,
        endpoint: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: dict[str, Any] = {"limit": max(1, min(limit, 500))}
        if model:
            clauses.append("selected_model = {model:String}")
            params["model"] = model
        if endpoint:
            clauses.append("endpoint = {endpoint:String}")
            params["endpoint"] = endpoint
        if status:
            clauses.append("status = {status:String}")
            params["status"] = status
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT {', '.join(_COLUMNS)} FROM request_logs {where} ORDER BY timestamp DESC LIMIT {{limit:UInt32}}"
        res = await asyncio.to_thread(self._client.query, sql, parameters=params)
        return self._rows_to_dicts(res)

    async def _since_rows(self, hours: int) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(hours=max(1, hours))
        sql = f"SELECT {', '.join(_COLUMNS)} FROM request_logs WHERE timestamp >= {{cutoff:DateTime64(3, 'UTC')}} ORDER BY timestamp ASC"
        res = await asyncio.to_thread(self._client.query, sql, parameters={"cutoff": cutoff})
        return self._rows_to_dicts(res)

    async def get_summary(self, hours: int = 24) -> dict[str, Any]:
        return summarize_records(await self._since_rows(hours), backend=self.name)

    async def get_timeseries(self, hours: int = 24, bucket_minutes: int = 5) -> list[dict[str, Any]]:
        return bucket_timeseries(await self._since_rows(hours), bucket_minutes=bucket_minutes)

    async def get_router_stats(self, hours: int = 24) -> dict[str, Any]:
        return summarize_routing(await self._since_rows(hours))

    async def clear_logs(self) -> int:
        cnt = await asyncio.to_thread(self._client.command, "SELECT count() FROM request_logs")
        await asyncio.to_thread(self._client.command, "TRUNCATE TABLE request_logs")
        return int(cnt)
