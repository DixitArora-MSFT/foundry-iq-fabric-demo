import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "chat"))

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

import telemetry


class TelemetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(cls.exporter))
        trace.set_tracer_provider(provider)

    def setUp(self):
        self.exporter.clear()

    def test_request_dependency_and_outgoing_context_are_correlated(self):
        incoming = "00-0123456789abcdef0123456789abcdef-0123456789abcdef-01"
        with telemetry.safe_span(
            "POST /api/chat", kind=telemetry.SpanKind.SERVER,
            context=telemetry.request_context({"traceparent": incoming}),
        ) as request:
            with telemetry.safe_span("Foundry IQ / Fabric HR retrieval", kind=telemetry.SpanKind.CLIENT):
                outgoing = telemetry.dependency_headers()["traceparent"]
                self.assertEqual(outgoing.split("-")[1], incoming.split("-")[1])
            telemetry.response_status(200)
            self.assertEqual(telemetry.trace_id(), incoming.split("-")[1])
        dependency, server = self.exporter.get_finished_spans()
        self.assertEqual(dependency.parent.span_id, request.get_span_context().span_id)
        self.assertEqual(server.attributes["http.response.status_code"], 200)

    def test_upstream_exception_content_is_never_recorded(self):
        with self.assertRaises(RuntimeError):
            with telemetry.safe_span("HR retrieval"):
                raise RuntimeError("secret-token and confidential HR answer")
        span, = self.exporter.get_finished_spans()
        self.assertEqual(span.status.status_code, telemetry.StatusCode.ERROR)
        self.assertEqual(span.attributes["error.type"], "RuntimeError")
        self.assertFalse(span.events)
        self.assertNotIn("secret-token", json.dumps(span.to_json()))
        self.assertNotIn("confidential", json.dumps(span.to_json()))
        self.assertIsNone(span.status.description)

    def test_handled_http_failure_marks_request_unsuccessful(self):
        with telemetry.safe_span("POST /api/chat"):
            telemetry.response_status(401)
        span, = self.exporter.get_finished_spans()
        self.assertEqual(span.status.status_code, telemetry.StatusCode.ERROR)
        self.assertEqual(span.attributes["http.response.status_code"], 401)


if __name__ == "__main__":
    unittest.main()
