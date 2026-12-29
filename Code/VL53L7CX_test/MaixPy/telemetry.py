"""Bounded, asynchronous OTLP/HTTP export for REST request traces."""
from functools import wraps

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

tracer = trace.get_tracer("sideeye.maixpy.rest")


def configure(config):
    provider = TracerProvider(
        resource=Resource.create({"service.name": config.OTEL_SERVICE_NAME}),
        # Record every REST request, including callers with sampling disabled.
        sampler=ALWAYS_ON,
    )
    exporter = OTLPSpanExporter(endpoint=config.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT,
                                timeout=3)
    provider.add_span_processor(BatchSpanProcessor(
        exporter, max_queue_size=512, max_export_batch_size=64,
        schedule_delay_millis=1000, export_timeout_millis=3000,
    ))
    trace.set_tracer_provider(provider)
    return provider


def request_operation(name):
    """Trace synchronous work only when called within a recorded request."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            if not trace.get_current_span().is_recording():
                return function(*args, **kwargs)
            with tracer.start_as_current_span(name):
                return function(*args, **kwargs)
        return wrapped
    return decorate
