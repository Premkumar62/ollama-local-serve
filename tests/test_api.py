import json

import httpx
import pytest

from app.config import Settings
from app.gateway import OllamaGateway
from app.main import create_app
from app.router import ModelRouter
from app.schemas import RouterConfigSchema, RoutingRuleSchema
from app.storage.sqlite_store import SQLiteStore


def _mock_ollama_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/api/tags":
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "qwen2.5-coder:latest", "size": 4_000_000_000},
                    {"name": "llama3.2:latest", "size": 2_000_000_000},
                ]
            },
        )
    if path == "/api/chat":
        body = json.loads(request.content.decode())
        if body.get("stream"):
            ndjson = (
                json.dumps({"message": {"content": "hel"}, "done": False})
                + "\n"
                + json.dumps(
                    {
                        "message": {"content": "lo"},
                        "done": True,
                        "prompt_eval_count": 5,
                        "eval_count": 2,
                    }
                )
                + "\n"
            )
            return httpx.Response(200, content=ndjson.encode(), headers={"content-type": "application/x-ndjson"})
        if "format" in body:
            return httpx.Response(
                200,
                json={
                    "message": {"role": "assistant", "content": '{"ok": true}'},
                    "prompt_eval_count": 4,
                    "eval_count": 3,
                },
            )
        if "tools" in body:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "tool_calls": [{"function": {"name": "ping", "arguments": {"host": "local"}}}],
                    },
                    "prompt_eval_count": 6,
                    "eval_count": 4,
                },
            )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "message": {"role": "assistant", "content": f"reply from {body['model']}"},
                "prompt_eval_count": 10,
                "eval_count": 5,
            },
        )
    if path == "/api/generate":
        return httpx.Response(
            200,
            json={"response": "generated", "prompt_eval_count": 3, "eval_count": 2},
        )
    if path == "/api/pull":
        return httpx.Response(200, json={"status": "success"})
    if path == "/api/delete":
        return httpx.Response(200, json={})
    return httpx.Response(404)


async def _make_app(api_key: str = "", rate_limit: int = 0):
    settings = Settings(api_key=api_key, rate_limit_max_requests=rate_limit, rate_limit_window_seconds=60)
    mock_http = httpx.AsyncClient(base_url="http://mock-ollama", transport=httpx.MockTransport(_mock_ollama_handler))
    gateway = OllamaGateway("http://mock-ollama", client=mock_http)
    store = SQLiteStore(":memory:")
    await store.connect()
    router = ModelRouter(
        RouterConfigSchema(
            enabled=True,
            default_model="llama3.2",
            fallback_chain=["llama3.2"],
            strategy="priority",
            rules=[
                RoutingRuleSchema(
                    task_type="code",
                    models=["qwen2.5-coder"],
                    keywords=["python", "refactor"],
                )
            ],
        )
    )
    app = create_app(settings, gateway=gateway, store=store, router=router)
    return app, store, mock_http


@pytest.mark.asyncio
async def test_gateway_end_to_end_flows():
    app, store, mock_http = await _make_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        h = await client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["status"] == "healthy"

        # Auto-routing selects qwen2.5-coder for coding prompt
        chat_resp = await client.post(
            "/api/chat",
            json={"model": "auto", "messages": [{"role": "user", "content": "refactor this python code"}]},
        )
        assert chat_resp.status_code == 200
        assert chat_resp.json()["routing"]["selected_model"] == "qwen2.5-coder:latest"
        assert chat_resp.json()["routing"]["reason"] == "matched_code"

        # Streaming chat captures token counts and routing headers
        stream_resp = await client.post(
            "/api/chat",
            json={"model": "auto", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
        )
        assert stream_resp.status_code == 200
        assert stream_resp.headers["x-selected-model"] == "llama3.2:latest"
        assert "hel" in stream_resp.text and "lo" in stream_resp.text

        # Structured output validates JSON Schema
        s_resp = await client.post(
            "/api/chat/structured",
            json={
                "model": "llama3.2",
                "messages": [{"role": "user", "content": "return ok"}],
                "format": {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
            },
        )
        assert s_resp.status_code == 200
        assert s_resp.json()["schema_valid"] is True
        assert s_resp.json()["response"] == {"ok": True}

        # Tool calling extracts normalized calls
        t_resp = await client.post(
            "/api/chat/tools",
            json={
                "model": "llama3.2",
                "messages": [{"role": "user", "content": "ping local"}],
                "tools": [{"type": "function", "function": {"name": "ping"}}],
            },
        )
        assert t_resp.status_code == 200
        assert t_resp.json()["tool_calls"] == [{"name": "ping", "arguments": {"host": "local"}}]

        # Summary reflects all 4 logged inference requests
        summary = (await client.get("/api/stats/summary")).json()
        assert summary["total_requests"] == 4
        assert summary["structured_validation_rate"] == 100.0
        assert summary["total_tool_calls"] == 1

        # Models endpoints
        assert (await client.get("/api/models")).json()["count"] == 2
        assert (await client.post("/api/models/pull", json={"name": "llama3.2"})).status_code == 200
        assert (await client.delete("/api/models/llama3.2")).status_code == 200

    await store.close()
    await mock_http.aclose()


@pytest.mark.asyncio
async def test_api_key_and_rate_limit_middleware():
    app, store, mock_http = await _make_app(api_key="secret-123", rate_limit=2)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Health is exempt from auth
        assert (await client.get("/api/health")).status_code == 200
        # Missing/wrong key -> 401
        assert (await client.get("/api/stats/summary")).status_code == 401
        assert (await client.get("/api/stats/summary", headers={"X-API-Key": "wrong"})).status_code == 401
        # Valid key passes until rate limit (2 authenticated requests) is hit
        assert (await client.get("/api/stats/summary", headers={"X-API-Key": "secret-123"})).status_code == 200
        assert (
            await client.get("/api/stats/summary", headers={"Authorization": "Bearer secret-123"})
        ).status_code == 200
        r5 = await client.get("/api/stats/summary", headers={"X-API-Key": "secret-123"})
        assert r5.status_code == 429

    await store.close()
    await mock_http.aclose()
