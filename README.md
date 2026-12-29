# Ollama Local Serve

A clean, solo-developer-friendly **local LLM serving gateway, router, observability stack, and MCP server** for Ollama.

Runs out of the box with 3 lightweight containers and zero-config SQLite storage — switch to ClickHouse or PostgreSQL/TimescaleDB via Compose profiles or environment variables.

## Architecture

```text
Clients (curl, Python, Cursor / Claude Desktop via stdio MCP)
        │
        ▼
FastAPI Gateway (:8000)
 ├── Optional API Key + Rate Limit middleware
 ├── Dynamic model: "auto" router (word-boundary keywords, priority / round-robin, fallback chain)
 ├── Structured outputs (/api/chat/structured + JSON Schema validation) & tool calling (/api/chat/tools)
 ├── OpenTelemetry tracing & metrics (optional, console or OTLP HTTP)
 └── Storage abstraction (MetricsStore)
      ├── SQLite (default — zero extra containers)
      ├── ClickHouse (optional profile: --profile clickhouse)
      └── PostgreSQL / TimescaleDB (optional profile: --profile timescaledb)
        │
        ├──► Ollama (:11434)
        └──► React + Recharts Dashboard (:3000 Docker / :5173 dev)
```

## Quick Start (Docker Compose)

```bash
make init && make up
```

Default stack runs **only 3 containers**: `ollama`, `api` (with SQLite persisted in a volume), and `frontend` (`http://localhost:3000`).

Optional variants:

```bash
make up-gpu          # Enable NVIDIA GPU reservation for Ollama
make up-clickhouse   # Start ClickHouse profile + set STORAGE_BACKEND=clickhouse
make up-timescaledb  # Start TimescaleDB profile + set STORAGE_BACKEND=postgres
make down            # Stop stack and optional profiles
```

## Local Development

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev,mcp,otel]"

cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

Frontend (in a second terminal):

```bash
cd frontend
npm install
npm run dev
```

## Run Tests

```bash
pytest
```

The test suite covers routing rules/word boundaries/round-robin/fallbacks, JSON Schema validation & tool extraction, SQLite aggregations & timeseries, end-to-end FastAPI flows (including streaming, auth, and rate limiting via mocked Ollama transport), and MCP tool/resource registration.

## REST API (15 routes)

| Endpoint | Purpose |
|---|---|
| `GET /api/health` (`/healthz`) | Service, Ollama, storage, and OTEL status |
| `GET /api/stats/summary` | Requests, tokens, tok/s, avg/P50/P95 latency, error rate, schema valid %, tool calls |
| `GET /api/stats/timeseries` | Bucketed request, error, token, and latency series |
| `GET /api/stats/logs` / `DELETE /api/stats/logs` | Filterable request logs (model, endpoint, status) & clear |
| `GET /api/router/config` / `PUT /api/router/config` | View or live-update strategy, fallback chain, and rules |
| `GET /api/router/stats` | Persisted routing distribution & fallback rate |
| `GET /api/models`, `POST /api/models/pull`, `DELETE /api/models/{name}` | Manage Ollama models |
| `POST /api/chat` | Streaming or non-streaming chat with `model: "auto"` routing |
| `POST /api/chat/structured` | JSON-Schema-enforced chat with validation tracking |
| `POST /api/chat/tools` | Tool-calling chat with normalized tool call extraction |
| `POST /api/generate` | Streaming or non-streaming text generation |

## MCP Server (Cursor / Claude Desktop)

Exposes **10 tools** (`list_models`, `pull_model`, `delete_model`, `chat`, `generate`, `chat_structured`, `get_health`, `get_metrics`, `get_request_logs`, `get_router_status`) and **2 resources** (`ollama://models`, `ollama://health`) over stdio.

Point Cursor or Claude Desktop at `mcp_server_config.json`:

```bash
python -m app.mcp_server
```

## Kubernetes (Helm)

```bash
helm install ollama-serve ./k8s
# CPU-only cluster:
helm install ollama-serve ./k8s --set ollama.gpu.enabled=false
# With ClickHouse or Postgres/TimescaleDB:
helm install ollama-serve ./k8s --set api.storageBackend=postgres --set api.postgresDsn=postgresql://...
```

## Why SQLite Default + Optional Backends?

- For solo dev and single-node deployments, SQLite in WAL mode gives zero-config persistence with real routing and validation history across restarts.
- Switching `STORAGE_BACKEND=clickhouse` or `STORAGE_BACKEND=postgres` swaps in the matching `MetricsStore` implementation without changing any API or frontend code.
