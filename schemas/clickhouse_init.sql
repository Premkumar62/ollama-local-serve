CREATE DATABASE IF NOT EXISTS ollama_metrics;

CREATE TABLE IF NOT EXISTS ollama_metrics.request_logs (
    id String,
    timestamp DateTime64(3, 'UTC'),
    endpoint LowCardinality(String),
    requested_model String,
    selected_model String,
    task_type Nullable(String),
    route_reason LowCardinality(String),
    fallback_used UInt8,
    status LowCardinality(String),
    latency_ms Float64,
    prompt_tokens UInt32,
    completion_tokens UInt32,
    total_tokens UInt32,
    schema_valid Nullable(UInt8),
    tool_calls_count UInt16,
    prompt_preview String,
    error_message Nullable(String)
)
ENGINE = MergeTree()
ORDER BY (timestamp, selected_model)
TTL toDateTime(timestamp) + INTERVAL 30 DAY;
