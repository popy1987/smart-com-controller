"""Independent GUI process."""

from __future__ import annotations

import json
import os
import signal
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import load_config, save_config
from .http_util import error_payload, read_json, send_bytes, send_json, split_path
from .paths import WEB_DIR, gui_pid_path, runtime_dir
from .serial_ports import list_serial_ports
from .service_log import read_service_log, setup_service_logger, write_service_log
from . import service_control


CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


def _service_url(path: str) -> str:
    config = load_config()
    return "http://127.0.0.1:%s%s" % (config["http"]["port"], path)


def proxy_service(method: str, path: str, payload: Dict[str, Any] = None) -> Dict[str, Any]:
    data = None
    headers = {"Accept": "application/json", "X-Smart-Com-Client": "gui"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(_service_url(path), data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=3) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {"ok": True}
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = error_payload(body or str(exc))
        parsed["http_status"] = exc.code
        return parsed
    except (URLError, OSError, TimeoutError):
        return {"ok": False, "error": "系统服务未运行", "service_down": True}


class GuiHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _log_api(self, path: str) -> None:
        if path in ("/api/gui/bootstrap", "/api/gui/service", "/api/gui/service-logs", "/api/gui/ops"):
            return
        if path.startswith("/api/"):
            write_service_log("web", "收到 API 调用: %s %s" % (self.command, path))

    def do_GET(self) -> None:
        path, _query = split_path(self)
        self._log_api(path)
        try:
            if path == "/api/gui/service":
                send_json(self, 200, service_control.status())
                return
            if path == "/api/gui/bootstrap":
                send_json(self, 200, self._bootstrap())
                return
            if path == "/api/gui/service-logs":
                send_json(
                    self,
                    200,
                    {
                        "ok": True,
                        "web": read_service_log("web"),
                        "controller": read_service_log("controller"),
                    },
                )
                return
            if path.startswith("/api/"):
                result = proxy_service("GET", path)
                status = int(result.pop("http_status", 200 if result.get("ok") else 503))
                send_json(self, status, result)
                return
            self._serve_static(path)
        except Exception as exc:
            send_json(self, 400, error_payload(str(exc)))

    def do_POST(self) -> None:
        path, _query = split_path(self)
        self._log_api(path)
        try:
            if path == "/api/gui/ops":
                payload = read_json(self)
                button = str(payload.get("button") or "").strip() or "未知按钮"
                write_service_log("web", "页面按钮操作: %s" % button)
                send_json(self, 200, {"ok": True})
                return
            if path == "/api/gui/service/start":
                send_json(self, 200, service_control.start())
                return
            if path == "/api/gui/service/stop":
                send_json(self, 200, service_control.stop())
                return
            if path == "/api/gui/service/restart":
                send_json(self, 200, service_control.restart())
                return
            if path.startswith("/api/"):
                payload = read_json(self)
                result = proxy_service("POST", path, payload)
                status = int(result.pop("http_status", 200 if result.get("ok") else 503))
                send_json(self, status, result)
                return
            send_json(self, 404, error_payload("接口不存在"))
        except Exception as exc:
            send_json(self, 400, error_payload(str(exc)))

    def do_PUT(self) -> None:
        path, _query = split_path(self)
        self._log_api(path)
        try:
            payload = read_json(self)
            if path == "/api/config":
                if service_control.status().get("api_reachable"):
                    result = proxy_service("PUT", "/api/config", payload)
                    status = int(result.pop("http_status", 200 if result.get("ok") else 503))
                    send_json(self, status, result)
                    return
                config = payload.get("config", payload)
                saved = save_config(config)
                send_json(
                    self,
                    200,
                    {
                        "ok": True,
                        "config": load_config(saved),
                        "restart_required": False,
                        "saved_offline": True,
                    },
                )
                return
            send_json(self, 404, error_payload("接口不存在"))
        except Exception as exc:
            send_json(self, 400, error_payload(str(exc)))

    def _bootstrap(self) -> Dict[str, Any]:
        service = service_control.status()
        if service.get("api_reachable"):
            config_resp = proxy_service("GET", "/api/config")
            status_resp = proxy_service("GET", "/api/status")
            ports_resp = proxy_service("GET", "/api/ports")
            return {
                "ok": True,
                "service": service,
                "config": config_resp.get("config") or load_config(),
                "status": status_resp if status_resp.get("ok") else None,
                "ports": ports_resp.get("ports") or list_serial_ports(),
            }
        return {
            "ok": True,
            "service": service,
            "config": load_config(),
            "status": None,
            "ports": list_serial_ports(),
        }

    def _serve_static(self, path: str) -> None:
        relative = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (WEB_DIR / relative).resolve()
        if WEB_DIR.resolve() not in target.parents and target != WEB_DIR.resolve():
            send_json(self, 404, error_payload("页面不存在"))
            return
        if not target.is_file():
            send_json(self, 404, error_payload("页面不存在"))
            return
        content_type = CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        send_bytes(self, 200, target.read_bytes(), content_type)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    open_browser = "--no-browser" not in args
    runtime_dir().mkdir(parents=True, exist_ok=True)
    setup_service_logger("web")
    config = load_config()
    host = "127.0.0.1"
    port = int(config["gui"]["port"])
    server = ThreadingHTTPServer((host, port), GuiHandler)
    gui_pid_path().write_text(str(os.getpid()), encoding="utf-8")
    write_service_log("web", "Web 服务已开启，监听 127.0.0.1:%s" % port)

    def shutdown(signum, frame) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    url = "http://%s:%s/" % (host, port)
    print("GUI: %s" % url)
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()
        try:
            if gui_pid_path().exists():
                gui_pid_path().unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
