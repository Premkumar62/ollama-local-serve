"""FastAPI gateway server for Ollama Local Serve."""

import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app import __version__
from app.config import Settings
from app.gateway import OllamaGateway
from app.middleware import APIKeyMiddleware, RateLimitMiddleware
from app.router import ModelRouter, RouteDecision, load_router_config
from app.schemas import (
    ChatRequest,
    GenerateRequest,
    HealthResponse,
    PullModelRequest,
    RouterConfigSchema,
    StructuredChatRequest,
    ToolChatRequest,
)
from app.storage import MetricsStore, RequestRecord, create_store
from app.structured import extract_tool_calls, parse_and_validate_json
from app.telemetry import Telemetry

logger = logging.getLogger(__name__)


def _prompt_from_messages(messages: list[dict[str, Any]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "user" and msg.get("content"):
            return str(msg["content"])
    return str(messages[-1].get("content", "")) if messages else ""


async def _safe_record(store: MetricsStore, telemetry: Telemetry, record: RequestRecord) -> None:
    telemetry.record_request(
        endpoint=record.endpoint,
        model=record.selected_model,
        status=record.status,
        latency_ms=record.latency_ms,
        total_tokens=record.total_tokens,
        schema_valid=record.schema_valid,
    )
    try:
        await store.record_request(record)
    except Exception as exc:  # noqa: BLE001 — metrics persistence must never break inference
        logger.warning("Failed to persist request record: %s", exc)


def create_app(
    settings: Settings | None = None,
    *,
    gateway: OllamaGateway | None = None,
    store: MetricsStore | None = None,
    router: ModelRouter | None = None,
) -> FastAPI:
    cfg = settings or Settings()
    ollama = gateway or OllamaGateway(cfg.ollama_host, timeout=cfg.ollama_timeout)
    metrics_store = store or create_store(cfg)
    model_router = router or ModelRouter(
        load_router_config(cfg.router_config_path, fallback_default=cfg.default_model)
    )
    if not cfg.router_enabled:
        model_router.update_config(model_router.config.model_copy(update={"enabled": False}))

    telemetry = Telemetry()
    started_at = time.monotonic()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            await metrics_store.connect()
        except Exception as exc:  # noqa: BLE001 — keep API alive in degraded mode if DB is down
            logger.warning("Storage backend failed to connect on startup: %s", exc)
        yield
        await metrics_store.close()
        await ollama.close()

    app = FastAPI(
        title="Ollama Local Serve",
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(
        RateLimitMiddleware,
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    app.add_middleware(APIKeyMiddleware, api_key=cfg.api_key)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    telemetry.setup(cfg, app)

    async def route_model(prompt: str, requested_model: str) -> RouteDecision:
        available: set[str] = set()
        if requested_model.lower() == "auto":
            try:
                models = await ollama.list_models()
                available = {str(m.get("name", "")) for m in models if m.get("name")}
            except httpx.HTTPError:
                available = set()
        with telemetry.span("router.select", {"requested_model": requested_model}):
            return model_router.select(prompt, requested_model, available_models=available)

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------
    @app.get("/api/health", response_model=HealthResponse)
    @app.get("/healthz", response_model=HealthResponse, include_in_schema=False)
    async def health() -> HealthResponse:
        ollama_ok = await ollama.is_reachable()
        storage_ok = await metrics_store.is_connected()
        return HealthResponse(
            status="healthy" if (ollama_ok and storage_ok) else "degraded",
            ollama_reachable=ollama_ok,
            storage_backend=metrics_store.name,
            storage_connected=storage_ok,
            otel_enabled=telemetry.enabled,
            uptime_seconds=round(time.monotonic() - started_at, 1),
        )

    # ------------------------------------------------------------------
    # Observability & Logs
    # ------------------------------------------------------------------
    @app.get("/api/stats/summary")
    async def stats_summary(hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
        return await metrics_store.get_summary(hours=hours)

    @app.get("/api/stats/timeseries")
    async def stats_timeseries(
        hours: int = Query(default=24, ge=1, le=720),
        bucket_minutes: int = Query(default=5, ge=1, le=120),
    ) -> dict[str, Any]:
        points = await metrics_store.get_timeseries(hours=hours, bucket_minutes=bucket_minutes)
        return {"hours": hours, "bucket_minutes": bucket_minutes, "points": points}

    @app.get("/api/stats/logs")
    async def stats_logs(
        limit: int = Query(default=50, ge=1, le=500),
        model: str | None = None,
        endpoint: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        logs = await metrics_store.get_logs(limit=limit, model=model, endpoint=endpoint, status=status)
        return {"count": len(logs), "logs": logs}

    @app.delete("/api/stats/logs")
    async def clear_logs() -> dict[str, Any]:
        deleted = await metrics_store.clear_logs()
        return {"deleted": deleted}

    # ------------------------------------------------------------------
    # Router
    # ------------------------------------------------------------------
    @app.get("/api/router/config")
    async def get_router_config() -> RouterConfigSchema:
        return model_router.config

    @app.put("/api/router/config")
    async def update_router_config(body: RouterConfigSchema) -> RouterConfigSchema:
        model_router.update_config(body)
        return model_router.config

    @app.get("/api/router/stats")
    async def get_router_stats(hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
        return await metrics_store.get_router_stats(hours=hours)

    # ------------------------------------------------------------------
    # Models
    # ------------------------------------------------------------------
    @app.get("/api/models")
    async def list_models() -> dict[str, Any]:
        try:
            models = await ollama.list_models()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Ollama unreachable: {exc}") from exc
        return {"count": len(models), "models": models}

    @app.post("/api/models/pull")
    async def pull_model(body: PullModelRequest) -> dict[str, Any]:
        try:
            result = await ollama.pull_model(body.name)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Failed to pull model: {exc}") from exc
        return {"model": body.name, "result": result}

    @app.delete("/api/models/{model_name:path}")
    async def delete_model(model_name: str) -> dict[str, Any]:
        try:
            await ollama.delete_model(model_name)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Failed to delete model: {exc}") from exc
        return {"deleted": model_name}

    # ------------------------------------------------------------------
    # Inference Endpoints
    # ------------------------------------------------------------------
    @app.post("/api/chat")
    async def chat(body: ChatRequest):
        messages = [m.model_dump() for m in body.messages]
        prompt = _prompt_from_messages(messages)
        decision = await route_model(prompt, body.model)
        payload: dict[str, Any] = {"model": decision.model, "messages": messages}
        if body.options:
            payload["options"] = body.options

        if body.stream:
            async def stream_events() -> AsyncIterator[str]:
                t0 = time.perf_counter()
                prompt_tok = 0
                comp_tok = 0
                status = "success"
                error_msg: str | None = None
                try:
                    with telemetry.span("ollama.chat.stream", {"model": decision.model}):
                        async for line in ollama.chat_stream(payload):
                            try:
                                chunk = json.loads(line)
                                prompt_tok = max(prompt_tok, int(chunk.get("prompt_eval_count") or 0))
                                comp_tok = max(comp_tok, int(chunk.get("eval_count") or 0))
                            except json.JSONDecodeError:
                                pass
                            yield f"{line}\n"
                except Exception as exc:  # noqa: BLE001 — emit NDJSON error frame before closing stream
                    status = "error"
                    error_msg = str(exc)
                    yield json.dumps({"error": str(exc)}) + "\n"
                finally:
                    await _safe_record(
                        metrics_store,
                        telemetry,
                        RequestRecord(
                            endpoint="/api/chat",
                            requested_model=body.model,
                            selected_model=decision.model,
                            task_type=decision.task_type,
                            route_reason=decision.reason,
                            fallback_used=decision.fallback_used,
                            status=status,
                            latency_ms=(time.perf_counter() - t0) * 1000.0,
                            prompt_tokens=prompt_tok,
                            completion_tokens=comp_tok,
                            total_tokens=prompt_tok + comp_tok,
                            prompt_preview=prompt,
                            error_message=error_msg,
                        ),
                    )

            return StreamingResponse(
                stream_events(),
                media_type="application/x-ndjson",
                headers={
                    "X-Selected-Model": decision.model,
                    "X-Route-Reason": decision.reason,
                },
            )

        t0 = time.perf_counter()
        try:
            with telemetry.span("ollama.chat", {"model": decision.model, "route_reason": decision.reason}):
                resp = await ollama.chat(payload)
        except httpx.HTTPError as exc:
            await _safe_record(
                metrics_store,
                telemetry,
                RequestRecord(
                    endpoint="/api/chat",
                    requested_model=body.model,
                    selected_model=decision.model,
                    task_type=decision.task_type,
                    route_reason=decision.reason,
                    fallback_used=decision.fallback_used,
                    status="error",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    prompt_preview=prompt,
                    error_message=str(exc),
                ),
            )
            raise HTTPException(status_code=502, detail=f"Ollama chat failed: {exc}") from exc

        prompt_tok = int(resp.get("prompt_eval_count") or 0)
        comp_tok = int(resp.get("eval_count") or 0)
        await _safe_record(
            metrics_store,
            telemetry,
            RequestRecord(
                endpoint="/api/chat",
                requested_model=body.model,
                selected_model=decision.model,
                task_type=decision.task_type,
                route_reason=decision.reason,
                fallback_used=decision.fallback_used,
                status="success",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                prompt_tokens=prompt_tok,
                completion_tokens=comp_tok,
                total_tokens=prompt_tok + comp_tok,
                prompt_preview=prompt,
            ),
        )
        return {
            **resp,
            "routing": {
                "requested_model": body.model,
                "selected_model": decision.model,
                "task_type": decision.task_type,
                "reason": decision.reason,
                "fallback_used": decision.fallback_used,
            },
        }

    @app.post("/api/chat/structured")
    async def chat_structured(body: StructuredChatRequest) -> dict[str, Any]:
        messages = [m.model_dump() for m in body.messages]
        prompt = _prompt_from_messages(messages)
        decision = await route_model(prompt, body.model)
        payload: dict[str, Any] = {
            "model": decision.model,
            "messages": messages,
            "format": body.format,
        }
        if body.options:
            payload["options"] = body.options

        t0 = time.perf_counter()
        try:
            with telemetry.span("ollama.chat.structured", {"model": decision.model}):
                resp = await ollama.chat(payload)
        except httpx.HTTPError as exc:
            await _safe_record(
                metrics_store,
                telemetry,
                RequestRecord(
                    endpoint="/api/chat/structured",
                    requested_model=body.model,
                    selected_model=decision.model,
                    task_type=decision.task_type,
                    route_reason=decision.reason,
                    fallback_used=decision.fallback_used,
                    status="error",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    schema_valid=False,
                    prompt_preview=prompt,
                    error_message=str(exc),
                ),
            )
            raise HTTPException(status_code=502, detail=f"Ollama structured chat failed: {exc}") from exc

        content = str(resp.get("message", {}).get("content", ""))
        validation = parse_and_validate_json(content, body.format)
        prompt_tok = int(resp.get("prompt_eval_count") or 0)
        comp_tok = int(resp.get("eval_count") or 0)
        await _safe_record(
            metrics_store,
            telemetry,
            RequestRecord(
                endpoint="/api/chat/structured",
                requested_model=body.model,
                selected_model=decision.model,
                task_type=decision.task_type,
                route_reason=decision.reason,
                fallback_used=decision.fallback_used,
                status="success" if validation.valid else "error",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                prompt_tokens=prompt_tok,
                completion_tokens=comp_tok,
                total_tokens=prompt_tok + comp_tok,
                schema_valid=validation.valid,
                prompt_preview=prompt,
                error_message="; ".join(validation.errors) if validation.errors else None,
            ),
        )
        return {
            "model": decision.model,
            "response": validation.parsed if validation.parsed is not None else content,
            "schema_valid": validation.valid,
            "validation_errors": validation.errors,
            "prompt_tokens": prompt_tok,
            "completion_tokens": comp_tok,
        }

    @app.post("/api/chat/tools")
    async def chat_tools(body: ToolChatRequest) -> dict[str, Any]:
        messages = [m.model_dump() for m in body.messages]
        prompt = _prompt_from_messages(messages)
        decision = await route_model(prompt, body.model)
        payload: dict[str, Any] = {
            "model": decision.model,
            "messages": messages,
            "tools": body.tools,
        }
        if body.options:
            payload["options"] = body.options

        t0 = time.perf_counter()
        try:
            with telemetry.span("ollama.chat.tools", {"model": decision.model}):
                resp = await ollama.chat(payload)
        except httpx.HTTPError as exc:
            await _safe_record(
                metrics_store,
                telemetry,
                RequestRecord(
                    endpoint="/api/chat/tools",
                    requested_model=body.model,
                    selected_model=decision.model,
                    task_type=decision.task_type,
                    route_reason=decision.reason,
                    fallback_used=decision.fallback_used,
                    status="error",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    prompt_preview=prompt,
                    error_message=str(exc),
                ),
            )
            raise HTTPException(status_code=502, detail=f"Ollama tool chat failed: {exc}") from exc

        tool_calls = extract_tool_calls(resp)
        prompt_tok = int(resp.get("prompt_eval_count") or 0)
        comp_tok = int(resp.get("eval_count") or 0)
        await _safe_record(
            metrics_store,
            telemetry,
            RequestRecord(
                endpoint="/api/chat/tools",
                requested_model=body.model,
                selected_model=decision.model,
                task_type=decision.task_type,
                route_reason=decision.reason,
                fallback_used=decision.fallback_used,
                status="success",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                prompt_tokens=prompt_tok,
                completion_tokens=comp_tok,
                total_tokens=prompt_tok + comp_tok,
                tool_calls_count=len(tool_calls),
                prompt_preview=prompt,
            ),
        )
        return {
            "model": decision.model,
            "message": resp.get("message", {}),
            "tool_calls": tool_calls,
            "prompt_tokens": prompt_tok,
            "completion_tokens": comp_tok,
        }

    @app.post("/api/generate")
    async def generate(body: GenerateRequest):
        decision = await route_model(body.prompt, body.model)
        payload: dict[str, Any] = {"model": decision.model, "prompt": body.prompt}
        if body.system:
            payload["system"] = body.system
        if body.options:
            payload["options"] = body.options

        if body.stream:
            async def stream_gen() -> AsyncIterator[str]:
                t0 = time.perf_counter()
                prompt_tok = 0
                comp_tok = 0
                status = "success"
                error_msg: str | None = None
                try:
                    with telemetry.span("ollama.generate.stream", {"model": decision.model}):
                        async for line in ollama.generate_stream(payload):
                            try:
                                chunk = json.loads(line)
                                prompt_tok = max(prompt_tok, int(chunk.get("prompt_eval_count") or 0))
                                comp_tok = max(comp_tok, int(chunk.get("eval_count") or 0))
                            except json.JSONDecodeError:
                                pass
                            yield f"{line}\n"
                except Exception as exc:  # noqa: BLE001 — emit NDJSON error frame before closing stream
                    status = "error"
                    error_msg = str(exc)
                    yield json.dumps({"error": str(exc)}) + "\n"
                finally:
                    await _safe_record(
                        metrics_store,
                        telemetry,
                        RequestRecord(
                            endpoint="/api/generate",
                            requested_model=body.model,
                            selected_model=decision.model,
                            task_type=decision.task_type,
                            route_reason=decision.reason,
                            fallback_used=decision.fallback_used,
                            status=status,
                            latency_ms=(time.perf_counter() - t0) * 1000.0,
                            prompt_tokens=prompt_tok,
                            completion_tokens=comp_tok,
                            total_tokens=prompt_tok + comp_tok,
                            prompt_preview=body.prompt,
                            error_message=error_msg,
                        ),
                    )

            return StreamingResponse(
                stream_gen(),
                media_type="application/x-ndjson",
                headers={
                    "X-Selected-Model": decision.model,
                    "X-Route-Reason": decision.reason,
                },
            )

        t0 = time.perf_counter()
        try:
            with telemetry.span("ollama.generate", {"model": decision.model}):
                resp = await ollama.generate(payload)
        except httpx.HTTPError as exc:
            await _safe_record(
                metrics_store,
                telemetry,
                RequestRecord(
                    endpoint="/api/generate",
                    requested_model=body.model,
                    selected_model=decision.model,
                    task_type=decision.task_type,
                    route_reason=decision.reason,
                    fallback_used=decision.fallback_used,
                    status="error",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    prompt_preview=body.prompt,
                    error_message=str(exc),
                ),
            )
            raise HTTPException(status_code=502, detail=f"Ollama generate failed: {exc}") from exc

        prompt_tok = int(resp.get("prompt_eval_count") or 0)
        comp_tok = int(resp.get("eval_count") or 0)
        await _safe_record(
            metrics_store,
            telemetry,
            RequestRecord(
                endpoint="/api/generate",
                requested_model=body.model,
                selected_model=decision.model,
                task_type=decision.task_type,
                route_reason=decision.reason,
                fallback_used=decision.fallback_used,
                status="success",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                prompt_tokens=prompt_tok,
                completion_tokens=comp_tok,
                total_tokens=prompt_tok + comp_tok,
                prompt_preview=body.prompt,
            ),
        )
        return resp

    return app


app = create_app()


def run() -> None:
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    run()
