FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY router_config.yaml ./

# Pass EXTRAS="otel,clickhouse,postgres,mcp" to bake optional backends into the image.
ARG EXTRAS="otel,clickhouse,postgres,mcp"
RUN pip install --no-cache-dir ".[${EXTRAS}]" \
    && mkdir -p /app/data \
    && useradd -m appuser \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
