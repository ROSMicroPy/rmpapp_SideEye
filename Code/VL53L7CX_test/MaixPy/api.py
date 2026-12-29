"""REST protocol and cached frames; also importable on CPython for tests."""
import json
import os
import math
import time
import asyncio
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace import SpanKind, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from telemetry import tracer, request_operation

ROUTES = frozenset(("/api/tof/settings", "/api/camera/settings", "/api/camera",
                    "/api/image.jpg", "/api/detections", "/api/health",
                    "/api/config", "/api/frame"))


def ticks_ms():
    return int(time.monotonic() * 1000)


def ticks_diff(a, b):
    return a - b


class State:
    def __init__(self, config, camera=None):
        self.config = config
        self.camera = camera
        self.frame = None
        self.last_frame_ms = None
        self.sequence = 0
        self.error = "Sensor initializing"
        self.range_settings = {"minRangeValidDistance": getattr(config, "minRangeValidDistance", 0),
                               "maxRangeValidDistance": getattr(config, "maxRangeValidDistance", 0)}
        self.settings_path = getattr(config, "TOF_SETTINGS_PATH", None)
        if self.settings_path:
            self.settings_path = os.path.expanduser(self.settings_path)
            try:
                with open(self.settings_path) as source:
                    self.range_settings = self.validated_ranges(json.load(source))
            except FileNotFoundError:
                pass
        self.orientation = {"rotation": 0, "flip_h": False, "flip_v": False}
        self.configure_tof({"rotation": getattr(config, "TOF_ROTATION", 0),
                            "flip_h": getattr(config, "TOF_FLIP_H", False),
                            "flip_v": getattr(config, "TOF_FLIP_V", False)})

    @request_operation("tof.validate_ranges")
    def validated_ranges(self, values):
        keys = ("minRangeValidDistance", "maxRangeValidDistance")
        if not isinstance(values, dict) or set(values) != set(keys) or any(
                type(values[k]) is not int or values[k] < 0 for k in keys):
            raise ValueError("Range distances must be nonnegative integer millimeters")
        low, high = (values[k] for k in keys)
        if low and high and low >= high:
            raise ValueError("Minimum distance must be less than maximum distance")
        return values.copy()

    @request_operation("tof.settings")
    def tof_settings(self):
        return dict(self.orientation, **self.range_settings)

    @request_operation("tof.configure")
    def configure_tof(self, values):
        if not isinstance(values, dict) or not values:
            raise ValueError("Provide ToF settings")
        orientation = self.orientation.copy()
        ranges = self.range_settings.copy()
        for key, value in values.items():
            if key in ranges:
                ranges[key] = value
            elif (key == "rotation" and type(value) is int and value in (0, 90, 180, 270)) or (
                    key in ("flip_h", "flip_v") and type(value) is bool):
                orientation[key] = value
            else:
                raise ValueError("Unknown or invalid ToF setting: " + key)
        ranges = self.validated_ranges(ranges)
        if ranges != self.range_settings and self.settings_path:
            # Commit to disk before reporting success or changing live settings.
            temporary = self.settings_path + ".tmp"
            with open(temporary, "w") as output:
                json.dump(ranges, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.settings_path)
        self.orientation, self.range_settings = orientation, ranges
        return self.tof_settings()

    def sensor_model(self):
        return getattr(self.config, "SENSOR_MODEL", "VL53L7CX")

    def native_shape(self):
        if self.sensor_model() == "VL53L9CX":
            return {2: (42, 54), 4: (20, 24), 6: (14, 18),
                    8: (10, 12), 12: (6, 8), 24: (4, 4)}[self.config.VL53L9_BINNING]
        side = 8 if self.config.RESOLUTION == 64 else 4
        return side, side

    def oriented_shape(self):
        rows, cols = self.native_shape()
        return (cols, rows) if self.orientation["rotation"] in (90, 270) else (rows, cols)

    @request_operation("tof.orient_frame")
    def oriented_frame(self):
        frame = self.frame.copy()
        rows, cols = frame["rows"], frame["cols"]
        ids = [[y * cols + x for x in range(cols)] for y in range(rows)]
        for _ in range(self.orientation["rotation"] // 90):
            ids = [list(row) for row in zip(*ids[::-1])]
        if self.orientation["flip_h"]:
            ids = [row[::-1] for row in ids]
        if self.orientation["flip_v"]:
            ids = ids[::-1]
        for key in ("distance_mm", "target_status", "targets_detected", "ranging_step",
                    "raw_distance_mm", "confidence", "filter_status", "reflectance",
                    "factory_distance_mm", "correction_applied"):
            if key in frame:
                frame[key] = [[self.frame[key][i // cols][i % cols] for i in row] for row in ids]
        frame["native_rows"], frame["native_cols"] = rows, cols
        frame["rows"], frame["cols"] = len(ids), len(ids[0])
        frame["zone_ids"] = ids
        frame["orientation"] = self.orientation.copy()
        frame.update(self.range_settings)
        low = self.range_settings["minRangeValidDistance"]
        high = self.range_settings["maxRangeValidDistance"]
        frame["distance_mm"] = [[
            None if value is None else -1 if low and value < low else
            -2 if high and value > high else value for value in row
        ] for row in frame["distance_mm"]]
        return frame

    def publish(self, result, now=None):
        rows, cols = self.native_shape()
        n = rows * cols
        now = ticks_ms() if now is None else now
        metadata = {}
        if self.sensor_model() == "VL53L9CX":
            if (not isinstance(result, dict) or result.get("sensor") != "VL53L9CX" or
                    (result.get("rows"), result.get("cols")) != (rows, cols) or
                    type(result.get("calibrated")) is not bool or
                    len(result.get("distance_mm", [])) != n or
                    len(result.get("ranging_step", [])) != n):
                raise ValueError("Unexpected VL53L9 frame")
            values = result["distance_mm"]
            processed = result['calibrated']
            if (any((v is None and not processed) or
                    (v is not None and (type(v) is not int or not 0 <= v <= 32767)) for v in values) or
                    any(type(v) is not int or v not in (0, 1) for v in result["ranging_step"])):
                raise ValueError("Invalid VL53L9 radial distance")
            # No target count/status exists without the separate ST ISP pipeline.
            statuses, targets = [None] * n, [None] * n
            metadata = {"calibrated": False, "distance_kind": "raw_radial",
                        "confidence_available": False, "binning": self.config.VL53L9_BINNING,
                        "ranging_step": [result["ranging_step"][i:i + cols] for i in range(0, n, cols)]}
            if processed:
                if result.get('distance_kind') != 'perpendicular' or result.get('confidence_available') is not True:
                    raise ValueError('Unexpected processed distance semantics')
                for key in ('confidence', 'filter_status', 'reflectance', 'raw_distance_mm'):
                    array = result.get(key)
                    if not isinstance(array, list) or len(array) != n:
                        raise ValueError('Missing processed map: ' + key)
                    for value in array:
                        if key in ('filter_status', 'raw_distance_mm'):
                            if type(value) is not int or value < 0 or (key == 'raw_distance_mm' and value > 32767):
                                raise ValueError('Invalid processed map: ' + key)
                        elif value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                            raise ValueError('Invalid processed map: ' + key)
                    metadata[key] = [array[i:i + cols] for i in range(0, n, cols)]
                if any(v is not None and (result['filter_status'][i] != 0 or result['confidence'][i] is None)
                       for i, v in enumerate(values)):
                    raise ValueError('Invalid filtered distance')
                if 'temporal_filter_enabled' in result:
                    if type(result['temporal_filter_enabled']) is not bool:
                        raise ValueError('Invalid temporal filter setting')
                    metadata['temporal_filter_enabled'] = result['temporal_filter_enabled']
                if 'distance_correction' in result:
                    factory, applied = result.get('factory_distance_mm'), result.get('correction_applied')
                    if (not isinstance(factory, list) or len(factory) != n or
                            not isinstance(applied, list) or len(applied) != n):
                        raise ValueError('Missing correction maps')
                    for old, new, used in zip(factory, values, applied):
                        if (type(used) is not bool or
                                (old is not None and (type(old) is not int or not 0 <= old <= 32767)) or
                                (old is None) != (new is None) or (used and old is None) or
                                (not used and old != new)):
                            raise ValueError('Invalid correction maps')
                    for key in ('factory_distance_mm', 'correction_applied'):
                        metadata[key] = [result[key][i:i+cols] for i in range(0, n, cols)]
                    metadata['distance_correction'] = result['distance_correction']
                metadata.update(calibrated=True, distance_kind='perpendicular', confidence_available=True,
                                processing=result.get('processing'), calibration_sha256=result.get('calibration_sha256'))
        else:
            distances, statuses, targets = result
            if any(len(values) != n for values in result):
                raise ValueError("Unexpected sensor frame size")
            values = [d if t > 0 and s in (5, 9) and d >= 0 else None
                      for d, s, t in zip(distances, statuses, targets)]
        self.sequence += 1
        self.frame = {
            "sensor": self.sensor_model(), "sequence": self.sequence,
            "timestamp_ms": now, "rows": rows, "cols": cols, "units": "mm",
            "distance_mm": [values[i:i + cols] for i in range(0, n, cols)],
            "target_status": [statuses[i:i + cols] for i in range(0, n, cols)],
            "targets_detected": [targets[i:i + cols] for i in range(0, n, cols)],
            **metadata,
        }
        self.last_frame_ms = now
        self.error = None

    @request_operation("http.route")
    def route(self, method, path, payload=None):
        if method == "OPTIONS":
            return 204, None
        path = path.split("?", 1)[0]
        if path == "/api/tof/settings" and method in ("GET", "POST"):
            try:
                return 200, self.tof_settings() if method == "GET" else self.configure_tof(payload)
            except ValueError as exc:
                return 400, {"error": str(exc)}
            except OSError as exc:
                return 500, {"error": "Could not persist ToF settings: " + str(exc)}
        if path == "/api/camera/settings" and method in ("GET", "POST"):
            if self.camera is None:
                return 503, {"error": "Camera unavailable"}
            try:
                return 200, self.camera.settings() if method == "GET" else self.camera.configure(payload)
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method != "GET":
            return 405, {"error": "Method not allowed"}
        path = path.split("?", 1)[0]
        if path in ("/api/camera", "/api/image.jpg", "/api/detections"):
            if self.camera is None:
                return 503, {"error": "Camera unavailable"}
            code, response = self.camera.response(path)
            if code == 200 and isinstance(response, dict) and 'geometry' in response:
                response = dict(response)
                geometry = dict(response['geometry'])
                if self.orientation['rotation'] in (90, 270):
                    geometry['tof_hfov_deg'], geometry['tof_vfov_deg'] = geometry['tof_vfov_deg'], geometry['tof_hfov_deg']
                response['geometry'] = geometry
            return code, response
        age = None if self.last_frame_ms is None else ticks_diff(ticks_ms(), self.last_frame_ms)
        ready = self.error is None and age is not None and age <= self.config.STALE_AFTER_MS
        if path == "/api/health":
            return (200 if ready else 503), {
                "ready": ready, "sensor": self.sensor_model(), "frame_age_ms": age,
                "error": self.error if self.error else (None if ready else "Sensor data stale"),
            }
        if path == "/api/config":
            rows, cols = self.oriented_shape()
            return 200, {"sensor": self.sensor_model(), "rows": rows, "cols": cols,
                         "ranging_hz": self.config.RANGING_HZ, "units": "mm",
                         "order": "oriented row-major", **self.range_settings, "orientation": self.orientation.copy(), "valid_statuses": [5, 9] if self.sensor_model() == "VL53L7CX" else [],
                         "confidence_available": self.sensor_model() == "VL53L7CX" or bool(self.frame and self.frame.get("confidence_available")),
                         "distance_kind": (self.frame.get("distance_kind", "raw_radial") if self.frame else "raw_radial") if self.sensor_model() == "VL53L9CX" else "sensor_distance",
                         "mounting": {"sensor_position": getattr(self.config, "SENSOR_POSITION", "left"),
                                      "viewpoint": "looking at camera lens", "populated_modules": 1,
                                      "offset_x_mm": getattr(self.config, "SENSOR_OFFSET_X_MM", -25.0),
                                      "alignment": "nominal-parallel-axes"}}
        if path == "/api/frame":
            if not ready:
                return 503, {"error": self.error or "Sensor data stale", "frame_age_ms": age}
            frame = self.oriented_frame()
            frame["age_ms"] = age
            return 200, frame
        return 404, {"error": "Not found"}


class HTTPServer:
    def __init__(self, state):
        self.state = state
        self.clients = 0

    async def _read_headers(self, reader):
        # Read bounded chunks: reject oversized headers before parsing.
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = await reader.read(128)
            if not chunk:
                raise ValueError("Incomplete request")
            data += chunk
            if len(data) > 2048:
                return data, 431
        return data, None

    def _parse_headers(self, data):
        head = data.split(b"\r\n\r\n", 1)[0]
        method, path, version = head.split(b"\r\n", 1)[0].decode().split(" ")
        if version not in ("HTTP/1.0", "HTTP/1.1") or not path.startswith("/"):
            raise ValueError("Malformed request")
        headers = {}
        for line in head.split(b"\r\n")[1:]:
            key, value = line.decode().split(":", 1)
            key = key.lower().strip()
            if key in headers:
                raise ValueError("Duplicate header")
            headers[key] = value.strip()
        return method, path, version, headers

    async def _request(self, reader, data, method, path, headers):
        payload = None
        if method == "POST" and path.split("?", 1)[0] in ("/api/camera/settings", "/api/tof/settings"):
            body = data.split(b"\r\n\r\n", 1)[1]
            if "transfer-encoding" in headers:
                raise ValueError("Transfer encoding unsupported")
            size = int(headers.get("content-length", "-1"))
            if not 0 < size <= 512:
                raise ValueError("Invalid body length")
            if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                raise ValueError("Expected JSON")
            with tracer.start_as_current_span("http.read_body"):
                while len(body) < size:
                    chunk = await reader.read(size - len(body))
                    if not chunk:
                        raise ValueError("Incomplete body")
                    body += chunk
            with tracer.start_as_current_span("http.decode_json"):
                payload = json.loads(body[:size])
        return self.state.route(method, path, payload)

    async def _respond(self, writer, status, payload):
        with tracer.start_as_current_span("http.serialize_response"):
            binary = isinstance(payload, bytes)
            body = payload if binary else (b"" if payload is None else json.dumps(payload).encode())
        trace.get_current_span().set_attribute("http.response.body.size", len(body))
        content_type = "image/jpeg" if binary else "application/json"
        reasons = {200: "OK", 204: "No Content", 400: "Bad Request",
                   404: "Not Found", 405: "Method Not Allowed", 408: "Request Timeout",
                   431: "Request Header Fields Too Large", 500: "Internal Server Error", 503: "Service Unavailable"}
        header = (
            "HTTP/1.1 %d %s\r\nContent-Type: %s\r\n"
            "Content-Length: %d\r\nConnection: close\r\nCache-Control: no-store\r\n"
            "Access-Control-Allow-Origin: %s\r\nVary: Origin\r\n"
            "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
            "Access-Control-Allow-Headers: Content-Type, traceparent, tracestate\r\n"
            "Allow: GET, POST, OPTIONS\r\n\r\n"
        ) % (status, reasons[status], content_type, len(body), self.state.config.CORS_ORIGIN)
        with tracer.start_as_current_span("http.write_response"):
            writer.write(header.encode())
            writer.write(body)
            await asyncio.wait_for(writer.drain(), 3)

    async def handle(self, reader, writer):
        started = time.time_ns()
        deadline = time.monotonic() + 3
        self.clients += 1
        headers = {}
        method, path, version = "HTTP", "", ""
        status, error = None, None
        rejected = self.clients > 4
        try:
            if not rejected:
                try:
                    data, status = await asyncio.wait_for(self._read_headers(reader), 3)
                    if status is None:
                        method, path, version, headers = self._parse_headers(data)
                except asyncio.TimeoutError as exc:
                    status, error = 408, exc
                except (ValueError, UnicodeError) as exc:
                    status, error = 400, exc
                except OSError as exc:
                    error = exc
            headers_done = time.time_ns()
            route = path.split("?", 1)[0]
            # Never use arbitrary paths/query strings or bodies as telemetry labels.
            known_methods = ("GET", "POST", "OPTIONS", "PUT", "DELETE", "HEAD", "PATCH", "CONNECT", "TRACE")
            traced_method = method if method in known_methods else "_OTHER"
            name = traced_method + " " + route if route in ROUTES else "HTTP request"
            context = TraceContextTextMapPropagator().extract(headers, context=Context())
            with tracer.start_as_current_span(name, context=context, kind=SpanKind.SERVER,
                                              start_time=started) as span:
                span.set_attribute("http.request.method", traced_method)
                span.set_attribute("url.scheme", "http")
                if route in ROUTES:
                    span.set_attribute("http.route", route)
                if version:
                    span.set_attribute("network.protocol.version", version.split("/")[1])
                span.set_attribute("sideeye.http.active_clients", self.clients)
                try:
                    if rejected:
                        span.set_attribute("error.type", "connection_limit")
                        span.set_status(StatusCode.ERROR)
                        span.add_event("http.connection_rejected")
                        return
                    with tracer.start_as_current_span("http.read_headers", start_time=started,
                                                      end_on_exit=False) as read_span:
                        if error is not None:
                            read_span.record_exception(error)
                            read_span.set_status(StatusCode.ERROR)
                        read_span.end(end_time=headers_done)
                    if error is not None:
                        span.record_exception(error)
                    if isinstance(error, OSError) and not isinstance(error, asyncio.TimeoutError):
                        span.set_attribute("error.type", type(error).__name__)
                        span.set_status(StatusCode.ERROR)
                        return
                    payload = {"error": {400: "Malformed request", 408: "Request timeout",
                                         431: "Headers too large"}.get(status, "Request failed")}
                    if status is None:
                        try:
                            status, payload = await asyncio.wait_for(
                                self._request(reader, data, method, path, headers),
                                max(0, deadline - time.monotonic()))
                        except asyncio.TimeoutError as exc:
                            span.record_exception(exc)
                            status, payload = 408, {"error": "Request timeout"}
                        except (ValueError, UnicodeError) as exc:
                            span.record_exception(exc)
                            status, payload = 400, {"error": "Malformed request"}
                        except Exception as exc:
                            span.record_exception(exc)
                            status, payload = 500, {"error": "Internal server error"}
                    span.set_attribute("http.response.status_code", status)
                    if status >= 500 or status == 408:
                        span.set_status(StatusCode.ERROR)
                        span.set_attribute("error.type", str(status))
                    await self._respond(writer, status, payload)
                except (OSError, asyncio.TimeoutError) as exc:
                    span.record_exception(exc)
                    span.set_status(StatusCode.ERROR)
                    span.set_attribute("error.type", type(exc).__name__)
                finally:
                    with tracer.start_as_current_span("http.close_connection") as close_span:
                        writer.close()
                        try:
                            await asyncio.wait_for(writer.wait_closed(), 1)
                        except (OSError, asyncio.TimeoutError) as exc:
                            close_span.record_exception(exc)
                            close_span.set_status(StatusCode.ERROR)
                            span.set_status(StatusCode.ERROR)
        finally:
            self.clients -= 1
            writer.close()
