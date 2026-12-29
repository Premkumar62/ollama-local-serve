import pytest

from app.storage.base import RequestRecord
from app.storage.sqlite_store import SQLiteStore


@pytest.mark.asyncio
async def test_sqlite_store_crud_and_aggregations():
    store = SQLiteStore(":memory:")
    await store.connect()
    try:
        assert await store.is_connected() is True

        await store.record_request(
            RequestRecord(
                endpoint="/api/chat",
                requested_model="auto",
                selected_model="qwen2.5-coder",
                task_type="code",
                route_reason="matched_code",
                status="success",
                latency_ms=100.0,
                prompt_tokens=10,
                completion_tokens=40,
                total_tokens=50,
                prompt_preview="fix python bug",
            )
        )
        await store.record_request(
            RequestRecord(
                endpoint="/api/chat/structured",
                requested_model="llama3.2",
                selected_model="llama3.2",
                route_reason="explicit",
                status="success",
                latency_ms=200.0,
                prompt_tokens=20,
                completion_tokens=30,
                total_tokens=50,
                schema_valid=True,
                prompt_preview="extract json",
            )
        )
        await store.record_request(
            RequestRecord(
                endpoint="/api/chat/tools",
                requested_model="auto",
                selected_model="llama3.2",
                route_reason="fallback_chain",
                fallback_used=True,
                status="error",
                latency_ms=300.0,
                tool_calls_count=2,
                prompt_preview="check weather",
            )
        )

        logs = await store.get_logs(limit=10)
        assert len(logs) == 3

        filtered = await store.get_logs(model="qwen2.5-coder", status="success")
        assert len(filtered) == 1
        assert filtered[0]["prompt_preview"] == "fix python bug"

        summary = await store.get_summary(hours=24)
        assert summary["storage_backend"] == "sqlite"
        assert summary["total_requests"] == 3
        assert summary["error_count"] == 1
        assert summary["total_tokens"] == 100
        assert summary["p50_latency_ms"] == 200.0
        assert summary["p95_latency_ms"] == 300.0
        assert summary["structured_validation_rate"] == 100.0
        assert summary["tool_requests"] == 1
        assert summary["total_tool_calls"] == 2

        router_stats = await store.get_router_stats(hours=24)
        assert router_stats["total_decisions"] == 3
        assert router_stats["by_task_type"]["code"] == 1
        assert router_stats["fallback_rate_percent"] == pytest.approx(33.3, abs=0.1)

        points = await store.get_timeseries(hours=24, bucket_minutes=60)
        assert len(points) >= 1
        assert sum(p["requests"] for p in points) == 3

        deleted = await store.clear_logs()
        assert deleted == 3
        assert await store.get_logs() == []
    finally:
        await store.close()
