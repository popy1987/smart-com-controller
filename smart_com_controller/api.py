"""Local REST API for the controller service."""

from __future__ import annotations

import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

from .http_util import error_payload, read_json, send_json, split_path
from .service_log import write_service_log

if TYPE_CHECKING:
    from .runtime import ServiceRuntime


CHANNEL_RE = re.compile(r"^/api/relay/channels/(\d+)(?:/(no|nc))?$")


def make_handler(runtime: "ServiceRuntime"):
    class ApiHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def _log_request(self, path: str) -> None:
            client = self.headers.get("X-Smart-Com-Client", "")
            polling = path in (
                "/api/health",
                "/api/status",
                "/api/config",
                "/api/ports",
                "/api/logger/file",
                "/api/logger/live",
            ) and self.command == "GET"
            if client == "gui" and polling:
                return
            source = "GUI" if client == "gui" else "外部"
            write_service_log("controller", "收到%s API 调用: %s %s" % (source, self.command, path))

        def do_GET(self) -> None:
            path, query = split_path(self)
            self._log_request(path)
            try:
                if path == "/api/health":
                    send_json(self, 200, {"ok": True, "service": "smart-com-controller"})
                    return
                if path == "/api/status":
                    send_json(self, 200, runtime.status())
                    return
                if path == "/api/config":
                    send_json(self, 200, {"ok": True, "config": runtime.get_config()})
                    return
                if path == "/api/ports":
                    send_json(self, 200, runtime.list_ports())
                    return
                if path == "/api/logger/file":
                    status = runtime.status()
                    send_json(self, 200, {"ok": True, **status["logger"]})
                    return
                if path == "/api/logger/live":
                    after_values = parse_qs(query).get("after") or ["0"]
                    send_json(self, 200, runtime.live_lines(int(after_values[0] or 0)))
                    return
                match = CHANNEL_RE.match(path)
                if match and match.group(2) is None:
                    result = runtime.relay_action(int(match.group(1)), "query", True, None)
                    send_json(self, 200, result)
                    return
                send_json(self, 404, error_payload("接口不存在"))
            except Exception as exc:
                send_json(self, 400, error_payload(str(exc)))

        def do_PUT(self) -> None:
            path, _query = split_path(self)
            self._log_request(path)
            try:
                if path != "/api/config":
                    send_json(self, 404, error_payload("接口不存在"))
                    return
                payload = read_json(self)
                config = payload.get("config", payload)
                send_json(self, 200, runtime.apply_config(config))
            except Exception as exc:
                send_json(self, 400, error_payload(str(exc)))

        def do_POST(self) -> None:
            path, _query = split_path(self)
            self._log_request(path)
            try:
                match = CHANNEL_RE.match(path)
                if match and match.group(2) in ("no", "nc"):
                    payload = read_json(self)
                    result = runtime.relay_action(
                        int(match.group(1)),
                        match.group(2),
                        payload.get("feedback"),
                        payload.get("timeout_ms"),
                    )
                    send_json(self, 200, result)
                    return
                if path == "/api/logger/file":
                    payload = read_json(self)
                    send_json(self, 200, runtime.switch_log_file(str(payload.get("path", ""))))
                    return
                if path == "/api/logger/file/default":
                    send_json(self, 200, runtime.restore_default_log_file())
                    return
                send_json(self, 404, error_payload("接口不存在"))
            except TimeoutError as exc:
                send_json(self, 504, error_payload(str(exc)))
            except RuntimeError as exc:
                send_json(self, 409, error_payload(str(exc)))
            except Exception as exc:
                send_json(self, 400, error_payload(str(exc)))

    return ApiHandler


def serve_api(runtime: "ServiceRuntime", host: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(runtime))
    return server
