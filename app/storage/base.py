"""Storage backend abstraction and shared aggregation helpers."""

import math
import uuid
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class RequestRecord:
    endpoint: str
    requested_model: str
    selected_model: str
    route_reason: str
    status: str  # "success" | "error"
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    task_type: str | None = None
    fallback_used: bool = False
    schema_valid: bool | None = None
    tool_calls_count: int = 0
    prompt_preview: str = ""
    error_message: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(pct / 100.0 * len(ordered)) - 1))
    return round(ordered[rank], 2)


def summarize_records(records: list[dict[str, Any]], backend: str) -> dict[str, Any]:
    total = len(records)
    if total == 0:
        return {
            "storage_backend": backend,
            "total_requests": 0,
            "error_count": 0,
            "error_rate_percent": 0.0,
            "total_prompt_tokens": 0,
            "total_completion_tokens": 0,
            "total_tokens": 0,
            "avg_latency_ms": 0.0,
            "p50_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "tokens_per_second": 0.0,
            "structured_total": 0,
            "structured_valid": 0,
            "structured_validation_rate": 0.0,
            "tool_requests": 0,
            "total_tool_calls": 0,
            "by_model": {},
        }

    errors = sum(1 for r in records if r["status"] != "success")
    latencies = [float(r["latency_ms"]) for r in records]
    prompt_tokens = sum(int(r["prompt_tokens"]) for r in records)
    completion_tokens = sum(int(r["completion_tokens"]) for r in records)
    total_tokens = sum(int(r["total_tokens"]) for r in records)
    total_latency_s = sum(latencies) / 1000.0

    structured = [r for r in records if r["schema_valid"] is not None]
    structured_valid = sum(1 for r in structured if bool(r["schema_valid"]))
    tool_requests = sum(1 for r in records if r["endpoint"] == "/api/chat/tools")
    total_tool_calls = sum(int(r["tool_calls_count"]) for r in records)

    by_model: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        grouped[r["selected_model"]].append(r)

    for model, rows in grouped.items():
        m_lat = [float(x["latency_ms"]) for x in rows]
        m_err = sum(1 for x in rows if x["status"] != "success")
        by_model[model] = {
            "requests": len(rows),
            "tokens": sum(int(x["total_tokens"]) for x in rows),
            "avg_latency_ms": round(sum(m_lat) / len(m_lat), 2),
            "error_rate_percent": round(m_err / len(rows) * 100.0, 1),
        }

    return {
        "storage_backend": backend,
        "total_requests": total,
        "error_count": errors,
        "error_rate_percent": round(errors / total * 100.0, 1),
        "total_prompt_tokens": prompt_tokens,
        "total_completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "avg_latency_ms": round(sum(latencies) / total, 2),
        "p50_latency_ms": _percentile(latencies, 50),
        "p95_latency_ms": _percentile(latencies, 95),
        "tokens_per_second": round(completion_tokens / total_latency_s, 1)
        if total_latency_s > 0
        else 0.0,
        "structured_total": len(structured),
        "structured_valid": structured_valid,
        "structured_validation_rate": round(structured_valid / len(structured) * 100.0, 1)
        if structured
        else 0.0,
        "tool_requests": tool_requests,
        "total_tool_calls": total_tool_calls,
        "by_model": by_model,
    }


def summarize_routing(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    if total == 0:
        return {
            "total_decisions": 0,
            "fallback_rate_percent": 0.0,
            "by_model": {},
            "by_task_type": {},
            "by_reason": {},
        }

    by_model: dict[str, int] = defaultdict(int)
    by_task: dict[str, int] = defaultdict(int)
    by_reason: dict[str, int] = defaultdict(int)
    fallbacks = 0

    for r in records:
        by_model[r["selected_model"]] += 1
        by_task[r["task_type"] or "unmatched"] += 1
        by_reason[r["route_reason"]] += 1
        if r["fallback_used"]:
            fallbacks += 1

    return {
        "total_decisions": total,
        "fallback_rate_percent": round(fallbacks / total * 100.0, 1),
        "by_model": dict(by_model),
        "by_task_type": dict(by_task),
        "by_reason": dict(by_reason),
    }


def bucket_timeseries(records: list[dict[str, Any]], bucket_minutes: int = 1) -> list[dict[str, Any]]:
    bucket_sec = max(1, bucket_minutes) * 60
    buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for r in records:
        ts_raw = r["timestamp"]
        dt = datetime.fromisoformat(ts_raw) if isinstance(ts_raw, str) else ts_raw
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        epoch = int(dt.timestamp())
        key = (epoch // bucket_sec) * bucket_sec
        buckets[key].append(r)

    points: list[dict[str, Any]] = []
    for key in sorted(buckets):
        rows = buckets[key]
        latencies = [float(x["latency_ms"]) for x in rows]
        points.append(
            {
                "bucket": datetime.fromtimestamp(key, tz=UTC).isoformat(),
                "requests": len(rows),
                "errors": sum(1 for x in rows if x["status"] != "success"),
                "tokens": sum(int(x["total_tokens"]) for x in rows),
                "avg_latency_ms": round(sum(latencies) / len(latencies), 2),
            }
        )
    return points


class MetricsStore(ABC):
    name: str

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    async def is_connected(self) -> bool: ...

    @abstractmethod
    async def record_request(self, record: RequestRecord) -> None: ...

    @abstractmethod
    async def get_logs(
        self,
        *,
        limit: int = 50,
        model: str | None = None,
        endpoint: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_summary(self, hours: int = 24) -> dict[str, Any]: ...

    @abstractmethod
    async def get_timeseries(self, hours: int = 24, bucket_minutes: int = 5) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_router_stats(self, hours: int = 24) -> dict[str, Any]: ...

    @abstractmethod
    async def clear_logs(self) -> int: ...
