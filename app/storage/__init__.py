"""Storage factory selecting SQLite (default), ClickHouse, or PostgreSQL/TimescaleDB."""

from app.config import Settings
from app.storage.base import MetricsStore, RequestRecord
from app.storage.sqlite_store import SQLiteStore


def create_store(settings: Settings) -> MetricsStore:
    if settings.storage_backend == "clickhouse":
        from app.storage.clickhouse_store import ClickHouseStore

        return ClickHouseStore(
            host=settings.clickhouse_host,
            port=settings.clickhouse_port,
            database=settings.clickhouse_database,
            user=settings.clickhouse_user,
            password=settings.clickhouse_password,
        )

    if settings.storage_backend == "postgres":
        from app.storage.postgres_store import PostgresStore

        return PostgresStore(dsn=settings.postgres_dsn)

    return SQLiteStore(path=settings.sqlite_path)


__all__ = ["MetricsStore", "RequestRecord", "create_store"]
