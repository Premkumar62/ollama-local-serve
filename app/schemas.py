"""Pydantic schemas for REST API requests and responses."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""


class ChatRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = False
    options: dict[str, Any] | None = None


class StructuredChatRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage] = Field(min_length=1)
    format: dict[str, Any]
    options: dict[str, Any] | None = None


class ToolChatRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage] = Field(min_length=1)
    tools: list[dict[str, Any]] = Field(min_length=1)
    options: dict[str, Any] | None = None


class GenerateRequest(BaseModel):
    model: str = "auto"
    prompt: str
    system: str | None = None
    stream: bool = False
    options: dict[str, Any] | None = None


class PullModelRequest(BaseModel):
    name: str = Field(min_length=1)


class RoutingRuleSchema(BaseModel):
    task_type: str = Field(min_length=1)
    models: list[str] = Field(min_length=1)
    keywords: list[str] = Field(min_length=1)


class RouterConfigSchema(BaseModel):
    enabled: bool = True
    default_model: str = "llama3.2"
    fallback_chain: list[str] = Field(default_factory=list)
    strategy: Literal["priority", "round-robin"] = "priority"
    rules: list[RoutingRuleSchema] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded"]
    ollama_reachable: bool
    storage_backend: str
    storage_connected: bool
    otel_enabled: bool
    uptime_seconds: float
