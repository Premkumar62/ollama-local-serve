"""Stdio MCP server exposing 10 tools and 2 resources for Cursor and Claude Desktop.

Usage:
    python -m app.mcp_server
"""

import json
import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

API_HOST = os.getenv("API_HOST", "http://localhost:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "")

mcp = MCPServer("ollama-local-serve")


def _headers() -> dict[str, str]:
    return {"X-API-Key": API_KEY} if API_KEY else {}


async def _get(path: str, timeout: float = 30.0) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=timeout, headers=_headers()) as client:
        resp = await client.get(f"{API_HOST}{path}")
        resp.raise_for_status()
        return dict(resp.json())


async def _post(path: str, body: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=timeout, headers=_headers()) as client:
        resp = await client.post(f"{API_HOST}{path}", json=body)
        resp.raise_for_status()
        return dict(resp.json())


async def _delete(path: str, timeout: float = 30.0) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=timeout, headers=_headers()) as client:
        resp = await client.delete(f"{API_HOST}{path}")
        resp.raise_for_status()
        return dict(resp.json())


# ------------------------------------------------------------------
# 10 Tools
# ------------------------------------------------------------------
@mcp.tool()
async def list_models() -> str:
    """List installed Ollama models via the gateway."""
    try:
        data = await _get("/api/models")
        models = data.get("models", [])
        if not models:
            return "No models installed."
        lines = [
            f"- {m.get('name', 'unknown')} ({m.get('size', 0) / (1024**3):.1f} GB)"
            for m in models
        ]
        return f"{len(models)} models installed:\n" + "\n".join(lines)
    except httpx.HTTPError as exc:
        return f"Error listing models: {exc}"


@mcp.tool()
async def pull_model(name: str) -> str:
    """Pull a model from the Ollama registry."""
    try:
        data = await _post("/api/models/pull", {"name": name}, timeout=600.0)
        return f"Pulled {name}: {json.dumps(data.get('result', {}))}"
    except httpx.HTTPError as exc:
        return f"Error pulling model {name}: {exc}"


@mcp.tool()
async def delete_model(name: str) -> str:
    """Delete an installed Ollama model."""
    try:
        await _delete(f"/api/models/{name}")
        return f"Deleted model: {name}"
    except httpx.HTTPError as exc:
        return f"Error deleting model {name}: {exc}"


@mcp.tool()
async def chat(message: str, model: str = "auto", system: str | None = None) -> str:
    """Send a chat message through the gateway (supports model='auto' routing)."""
    try:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": message})
        data = await _post("/api/chat", {"model": model, "messages": messages, "stream": False})
        content = data.get("message", {}).get("content", "")
        routing = data.get("routing", {})
        selected = routing.get("selected_model", model)
        reason = routing.get("reason", "explicit")
        return f"{content}\n\n---\nModel: {selected} (route: {reason})"
    except httpx.HTTPError as exc:
        return f"Error in chat: {exc}"


@mcp.tool()
async def generate(prompt: str, model: str = "auto", system: str | None = None) -> str:
    """Generate a single-turn text completion through the gateway."""
    try:
        body: dict[str, Any] = {"model": model, "prompt": prompt, "stream": False}
        if system:
            body["system"] = system
        data = await _post("/api/generate", body)
        return str(data.get("response", ""))
    except httpx.HTTPError as exc:
        return f"Error in generate: {exc}"


@mcp.tool()
async def chat_structured(
    message: str,
    schema: dict[str, Any],
    model: str = "auto",
    system: str | None = None,
) -> str:
    """Run a chat request constrained and validated against a JSON Schema."""
    try:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": message})
        data = await _post(
            "/api/chat/structured",
            {"model": model, "messages": messages, "format": schema},
        )
        valid = data.get("schema_valid", False)
        errors = data.get("validation_errors", [])
        body = json.dumps(data.get("response"), indent=2)
        suffix = f"Schema valid: {valid}"
        if errors:
            suffix += f" | Errors: {', '.join(errors)}"
        return f"{body}\n\n{suffix}"
    except httpx.HTTPError as exc:
        return f"Error in structured chat: {exc}"


@mcp.tool()
async def get_health() -> str:
    """Check health of Ollama, storage backend, and OpenTelemetry."""
    try:
        data = await _get("/api/health")
        return (
            f"Status: {data.get('status')}\n"
            f"Ollama reachable: {data.get('ollama_reachable')}\n"
            f"Storage: {data.get('storage_backend')} (connected={data.get('storage_connected')})\n"
            f"OTEL enabled: {data.get('otel_enabled')}\n"
            f"Uptime: {data.get('uptime_seconds')}s"
        )
    except httpx.HTTPError as exc:
        return f"Error checking health: {exc}"


@mcp.tool()
async def get_metrics(hours: int = 24) -> str:
    """Get aggregated request, latency, token, structured-output, and tool metrics."""
    try:
        data = await _get(f"/api/stats/summary?hours={hours}")
        return (
            f"Backend: {data.get('storage_backend')}\n"
            f"Requests: {data.get('total_requests')} (errors: {data.get('error_rate_percent')}%)\n"
            f"Tokens: {data.get('total_tokens')} ({data.get('tokens_per_second')} tok/s)\n"
            f"Latency P50/P95: {data.get('p50_latency_ms')}ms / {data.get('p95_latency_ms')}ms\n"
            f"Structured valid rate: {data.get('structured_validation_rate')}%\n"
            f"Tool calls: {data.get('total_tool_calls')} across {data.get('tool_requests')} requests"
        )
    except httpx.HTTPError as exc:
        return f"Error getting metrics: {exc}"


@mcp.tool()
async def get_request_logs(limit: int = 10) -> str:
    """Fetch recent request logs from the gateway."""
    try:
        capped = max(1, min(limit, 50))
        data = await _get(f"/api/stats/logs?limit={capped}")
        logs = data.get("logs", [])
        if not logs:
            return "No request logs found."
        lines = [
            f"[{log['status'].upper()}] {log['endpoint']} | {log['selected_model']} | "
            f"{log['latency_ms']}ms | {log['total_tokens']} tok | {log['prompt_preview'][:60]}"
            for log in logs
        ]
        return "\n".join(lines)
    except httpx.HTTPError as exc:
        return f"Error getting logs: {exc}"


@mcp.tool()
async def get_router_status() -> str:
    """Get active router rules, strategy, fallback chain, and routing stats."""
    try:
        cfg = await _get("/api/router/config")
        stats = await _get("/api/router/stats")
        return json.dumps({"config": cfg, "stats": stats}, indent=2)
    except httpx.HTTPError as exc:
        return f"Error getting router status: {exc}"


# ------------------------------------------------------------------
# 2 Resources
# ------------------------------------------------------------------
@mcp.resource("ollama://models")
async def models_resource() -> str:
    """Currently installed Ollama models."""
    return await list_models()


@mcp.resource("ollama://health")
async def health_resource() -> str:
    """Current gateway health status."""
    return await get_health()


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
