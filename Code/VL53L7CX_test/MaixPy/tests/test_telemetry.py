"""Real SDK spans with in-memory export; no device or collector required."""
import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import api
import config
import telemetry
from opentelemetry.trace import SpanKind, StatusCode
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


class TracingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.exporter = InMemorySpanExporter()
        self.provider = TracerProvider()
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        tracer = self.provider.get_tracer('test')
        for module in (api, telemetry):
            patcher = patch.object(module, 'tracer', tracer)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.provider.shutdown)
        self.state = api.State(SimpleNamespace(RESOLUTION=16, RANGING_HZ=10,
                               STALE_AFTER_MS=2000, CORS_ORIGIN='*'))
        self.http = api.HTTPServer(self.state)

    async def request(self, raw):
        reader = asyncio.StreamReader()
        reader.feed_data(raw)
        reader.feed_eof()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        await self.http.handle(reader, writer)
        self.assertEqual(self.http.clients, 0)
        return b''.join(call.args[0] for call in writer.write.call_args_list)

    def server_spans(self):
        return [s for s in self.exporter.get_finished_spans() if s.kind == SpanKind.SERVER]

    async def test_parent_and_complete_request_tree(self):
        raw = (b'GET /api/config?secret=hidden HTTP/1.1\r\n'
               b'Traceparent: 00-12345678901234567890123456789012-1234567890123456-01\r\n'
               b'Tracestate: vendor=value\r\n\r\n')
        response = await self.request(raw)
        self.assertIn(b'200 OK', response)
        self.assertIn(b'Content-Type, traceparent, tracestate', response)
        root, = self.server_spans()
        self.assertEqual(root.context.trace_id, int('12345678901234567890123456789012', 16))
        self.assertEqual(root.parent.span_id, int('1234567890123456', 16))
        self.assertEqual(root.context.trace_state.get('vendor'), 'value')
        self.assertEqual(root.attributes['http.response.status_code'], 200)
        spans = self.exporter.get_finished_spans()
        self.assertTrue({'http.read_headers', 'http.route', 'http.serialize_response',
                         'http.write_response', 'http.close_connection'} <= {s.name for s in spans})
        for span in spans:
            self.assertEqual(span.context.trace_id, root.context.trace_id)
            self.assertNotIn('hidden', str(span.attributes))
            if span is not root:
                self.assertGreaterEqual(span.start_time, root.start_time)
                self.assertLessEqual(span.end_time, root.end_time)

    async def test_post_and_tof_operations(self):
        body = b'{"rotation":90}'
        response = await self.request(b'POST /api/tof/settings HTTP/1.1\r\n'
            b'Content-Type: application/json\r\nContent-Length: ' + str(len(body)).encode()
            + b'\r\n\r\n' + body)
        self.assertIn(b'200 OK', response)
        spans = self.exporter.get_finished_spans()
        self.assertTrue({'http.read_body', 'http.decode_json', 'tof.configure',
                         'tof.validate_ranges', 'tof.settings'} <= {s.name for s in spans})
        root, = self.server_spans()
        self.assertTrue(all(s.context.trace_id == root.context.trace_id for s in spans))

    async def test_errors_are_exported(self):
        for raw, status in [(b'bad\r\n\r\n', 400),
                            (b'GET /api/frame HTTP/1.1\r\n\r\n', 503),
                            (b'GET / HTTP/1.1\r\nX: ' + b'a' * 2100 + b'\r\n\r\n', 431)]:
            self.exporter.clear()
            response = await self.request(raw)
            self.assertIn(str(status).encode(), response)
            root, = self.server_spans()
            self.assertEqual(root.attributes['http.response.status_code'], status)
            if status == 503:
                self.assertEqual(root.status.status_code, StatusCode.ERROR)
        self.exporter.clear()
        with patch.object(self.state, 'route', side_effect=RuntimeError('broken')):
            self.assertIn(b'500 Internal Server Error', await self.request(b'GET /api/config HTTP/1.1\r\n\r\n'))
        root, = self.server_spans()
        self.assertEqual(root.status.status_code, StatusCode.ERROR)
        self.assertTrue(any(e.name == 'exception' for e in root.events))

    async def test_timeout_and_connection_limit(self):
        with patch.object(self.http, '_read_headers', side_effect=asyncio.TimeoutError):
            self.assertIn(b'408 Request Timeout', await self.request(b''))
        self.assertEqual(self.server_spans()[0].status.status_code, StatusCode.ERROR)
        self.exporter.clear()
        self.http.clients = 4
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        await self.http.handle(asyncio.StreamReader(), writer)
        writer.write.assert_not_called()
        writer.close.assert_called()
        root, = self.server_spans()
        self.assertEqual(root.attributes['error.type'], 'connection_limit')
        self.assertEqual(self.http.clients, 4)

    async def test_concurrent_requests_do_not_share_context(self):
        await asyncio.gather(*(self.request(b'GET /api/config HTTP/1.1\r\n\r\n') for _ in range(3)))
        roots = self.server_spans()
        self.assertEqual(len({s.context.trace_id for s in roots}), 3)
        self.assertTrue(all(s.parent is None for s in roots))
        self.assertEqual(len(self.exporter.get_finished_spans()), 6 * 3)

    def test_no_background_spans(self):
        self.state.tof_settings()
        self.assertEqual(self.exporter.get_finished_spans(), ())


class ExportConfigurationTests(unittest.TestCase):
    def test_http_export_configuration_and_shutdown(self):
        with patch.object(telemetry, 'OTLPSpanExporter') as exporter, \
                patch.object(telemetry.trace, 'set_tracer_provider'):
            provider = telemetry.configure(config)
            try:
                exporter.assert_called_once_with(
                    endpoint='http://192.168.8.100:4318/v1/traces', timeout=3)
                self.assertEqual(provider.resource.attributes['service.name'], 'sideeye-maixpy')
            finally:
                provider.shutdown()
            exporter.return_value.shutdown.assert_called_once()
