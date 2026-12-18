"""Content-free request and dependency tracing for the chat gateway."""

import os
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode

TRACER = trace.get_tracer("foundry-iq-chat")


def configure():
    connection = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not connection:
        return
    from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter

    provider = TracerProvider(resource=Resource.create({
        "service.name": "foundry-iq-chat",
        "service.version": "2026-10-15.2",
    }))
    provider.add_span_processor(BatchSpanProcessor(
        AzureMonitorTraceExporter(connection_string=connection),
    ))
    trace.set_tracer_provider(provider)
    with safe_span("chat.startup"):
        pass
    print("Application Insights tracing enabled (message and credential capture disabled).")


@contextmanager
def safe_span(name, *, kind=SpanKind.INTERNAL, context=None, attributes=None):
    # Upstream error text can contain HR answers; never auto-record exceptions.
    with TRACER.start_as_current_span(
        name, kind=kind, context=context, attributes=attributes,
        record_exception=False, set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except Exception as error:
            span.set_attribute("error.type", type(error).__name__)
            span.set_status(Status(StatusCode.ERROR))
            raise


def dependency_headers():
    headers = {}
    inject(headers)
    return headers


def request_context(headers):
    return extract({"traceparent": headers.get("traceparent", ""),
                    "tracestate": headers.get("tracestate", "")})


def response_status(status):
    span = trace.get_current_span()
    span.set_attribute("http.response.status_code", status)
    if status >= 400:
        span.set_status(Status(StatusCode.ERROR))


def trace_id():
    context = trace.get_current_span().get_span_context()
    return f"{context.trace_id:032x}" if context.is_valid else None
