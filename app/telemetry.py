"""Optional OpenTelemetry tracing and metrics instrumentation."""

import logging
from contextlib import nullcontext
from typing import Any

from app.config import Settings

logger = logging.getLogger(__name__)


class Telemetry:
    """Thin wrapper over OpenTelemetry that safely degrades to no-op when disabled."""

    def __init__(self) -> None:
        self.enabled = False
        self._tracer: Any = None
        self._request_counter: Any = None
        self._token_counter: Any = None
        self._latency_hist: Any = None
        self._schema_counter: Any = None

    def setup(self, settings: Settings, app: Any = None) -> None:
        if not settings.otel_enabled:
            return

        try:
            from opentelemetry import metrics, trace
            from opentelemetry.sdk.metrics import MeterProvider
            from opentelemetry.sdk.metrics.export import (
                ConsoleMetricExporter,
                PeriodicExportingMetricReader,
            )
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import (
                BatchSpanProcessor,
                ConsoleSpanExporter,
                SimpleSpanProcessor,
            )
        except ImportError:
            logger.warning("OTEL_ENABLED=true but opentelemetry packages are not installed.")
            return

        resource = Resource.create({"service.name": settings.otel_service_name})
        tracer_provider = TracerProvider(resource=resource)

        endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
        if endpoint:
            from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            tracer_provider.add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
            )
            metric_exporter: Any = OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics")
        else:
            tracer_provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
            metric_exporter = ConsoleMetricExporter()

        trace.set_tracer_provider(tracer_provider)
        meter_provider = MeterProvider(
            resource=resource,
            metric_readers=[PeriodicExportingMetricReader(metric_exporter)],
        )
        metrics.set_meter_provider(meter_provider)

        self._tracer = trace.get_tracer(settings.otel_service_name)
        meter = metrics.get_meter(settings.otel_service_name)
        self._request_counter = meter.create_counter("llm.requests", unit="1")
        self._token_counter = meter.create_counter("llm.tokens", unit="1")
        self._latency_hist = meter.create_histogram("llm.latency_ms", unit="ms")
        self._schema_counter = meter.create_counter("llm.schema_validations", unit="1")

        if app is not None:
            try:
                from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

                FastAPIInstrumentor.instrument_app(app)
            except ImportError:
                logger.debug("opentelemetry-instrumentation-fastapi not installed; skipping.")

        self.enabled = True
        logger.info("OpenTelemetry enabled (service=%s)", settings.otel_service_name)

    def span(self, name: str, attributes: dict[str, Any] | None = None) -> Any:
        if not self.enabled or self._tracer is None:
            return nullcontext()
        return self._tracer.start_as_current_span(name, attributes=attributes or {})

    def record_request(
        self,
        *,
        endpoint: str,
        model: str,
        status: str,
        latency_ms: float,
        total_tokens: int,
        schema_valid: bool | None = None,
    ) -> None:
        if not self.enabled:
            return
        attrs = {"endpoint": endpoint, "model": model, "status": status}
        self._request_counter.add(1, attrs)
        self._latency_hist.record(latency_ms, attrs)
        if total_tokens > 0:
            self._token_counter.add(total_tokens, attrs)
        if schema_valid is not None:
            self._schema_counter.add(1, {"model": model, "valid": str(schema_valid).lower()})
