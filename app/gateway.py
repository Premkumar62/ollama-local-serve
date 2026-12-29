"""Thin async HTTP gateway for communicating with an Ollama instance."""

from collections.abc import AsyncIterator
from typing import Any

import httpx


class OllamaGateway:
    def __init__(
        self,
        base_url: str,
        timeout: float = 120.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout, connect=10.0),
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def list_models(self) -> list[dict[str, Any]]:
        resp = await self._client.get("/api/tags", timeout=10.0)
        resp.raise_for_status()
        return list(resp.json().get("models", []))

    async def is_reachable(self) -> bool:
        try:
            await self.list_models()
            return True
        except httpx.HTTPError:
            return False

    async def pull_model(self, name: str) -> dict[str, Any]:
        resp = await self._client.post(
            "/api/pull",
            json={"name": name, "stream": False},
            timeout=600.0,
        )
        resp.raise_for_status()
        return dict(resp.json())

    async def delete_model(self, name: str) -> None:
        resp = await self._client.request("DELETE", "/api/delete", json={"name": name}, timeout=30.0)
        resp.raise_for_status()

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = {**payload, "stream": False}
        resp = await self._client.post("/api/chat", json=body)
        resp.raise_for_status()
        return dict(resp.json())

    async def chat_stream(self, payload: dict[str, Any]) -> AsyncIterator[str]:
        body = {**payload, "stream": True}
        async with self._client.stream("POST", "/api/chat", json=body) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line:
                    yield line

    async def generate(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = {**payload, "stream": False}
        resp = await self._client.post("/api/generate", json=body)
        resp.raise_for_status()
        return dict(resp.json())

    async def generate_stream(self, payload: dict[str, Any]) -> AsyncIterator[str]:
        body = {**payload, "stream": True}
        async with self._client.stream("POST", "/api/generate", json=body) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line:
                    yield line
