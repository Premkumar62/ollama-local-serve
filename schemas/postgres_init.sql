CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS request_logs (
    id TEXT NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    endpoint TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    selected_model TEXT NOT NULL,
    task_type TEXT,
    route_reason TEXT NOT NULL,
    fallback_used BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    schema_valid BOOLEAN,
    tool_calls_count INTEGER NOT NULL DEFAULT 0,
    prompt_preview TEXT NOT NULL DEFAULT '',
    error_message TEXT
);

SELECT create_hypertable('request_logs', 'timestamp', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_request_logs_model_ts
    ON request_logs (selected_model, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_request_logs_endpoint_ts
    ON request_logs (endpoint, timestamp DESC);
