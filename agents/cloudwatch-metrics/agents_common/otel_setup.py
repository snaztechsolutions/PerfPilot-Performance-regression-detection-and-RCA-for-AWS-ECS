import functools
import logging
import os

logger = logging.getLogger(__name__)


def init_otel(service_name: str):
    """
    Initialize an OpenTelemetry tracer when OTLP endpoint env vars are set.
    Returns None if OpenTelemetry is unavailable or no endpoint is configured,
    in which case the caller runs without tracing.
    """
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
    )
    if not endpoint:
        return None

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    except ImportError:
        logger.warning("OpenTelemetry SDK not installed; skipping init")
        return None

    # Exporter setup can fail on a bad endpoint or a missing proto package.
    # Tracing is optional, so failures here must not stop the container.
    try:
        resource = Resource.create(
            {
                "service.name": service_name,
                "deployment.environment": os.environ.get("ENVIRONMENT", "dev"),
            }
        )
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)
        return trace.get_tracer(__name__)
    except Exception as exc:
        logger.warning("OTEL init failed, continuing without tracing: %s", exc)
        return None


def traced(tracer, name: str):
    """Decorator that wraps a function in a span when a tracer is available."""
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if tracer is None:
                return fn(*args, **kwargs)
            with tracer.start_as_current_span(name):
                return fn(*args, **kwargs)
        return wrapper
    return decorator
