"""Application configuration loaded from environment variables."""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core Ollama target
    ollama_host: str = "http://localhost:11434"
    ollama_timeout: float = 120.0
    default_model: str = "llama3.2"

    # Storage backend
    storage_backend: Literal["sqlite", "clickhouse", "postgres"] = "sqlite"
    sqlite_path: str = "./data/metrics.db"

    # ClickHouse (optional)
    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_database: str = "ollama_metrics"
    clickhouse_user: str = "default"
    clickhouse_password: str = ""

    # PostgreSQL / TimescaleDB (optional)
    postgres_dsn: str = "postgresql://ollama:ollama@localhost:5432/ollama_metrics"

    # Smart model router
    router_enabled: bool = True
    router_config_path: str = "./router_config.yaml"

    # OpenTelemetry (optional)
    otel_enabled: bool = False
    otel_service_name: str = "ollama-local-serve"
    otel_exporter_otlp_endpoint: str = ""

    # Security & CORS
    api_key: str = ""
    rate_limit_max_requests: int = 0
    rate_limit_window_seconds: int = 60
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]
