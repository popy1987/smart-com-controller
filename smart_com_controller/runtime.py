"""Service runtime: serial roles, relay control, and UART logging."""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional

from .config import load_config, port_by_role, save_config
from .log_writer import LogWriter
from .uart_live import UartLiveBuffer
from .relay_protocol import (
    OP_CLOSE,
    OP_CLOSE_FEEDBACK,
    OP_OPEN,
    OP_OPEN_FEEDBACK,
    OP_QUERY,
    build_frame,
    discussion_state,
    parse_feedback,
    protocol_state_name,
)
from .serial_ports import close_quietly, device_exists, list_serial_ports, open_serial


class ServiceRuntime:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._relay_lock = threading.Lock()
        self.config = load_config()
        self.live = UartLiveBuffer()
        self.logger = LogWriter(on_line=self.live.append)
        self._relay_serial = None
        self._log_serial = None
        self._status = {
            "relay": self._empty_port_status("relay"),
            "uart_log": self._empty_port_status("uart_log"),
        }
        self._stop = threading.Event()
        self._log_thread: Optional[threading.Thread] = None
        self._monitor_thread: Optional[threading.Thread] = None
        self.http_restart_required = False

    def start(self) -> None:
        with self._lock:
            self.logger.configure(self.config["logger"])
            self._open_roles_locked()
        self._stop.clear()
        self._log_thread = threading.Thread(target=self._log_loop, name="uart-log", daemon=True)
        self._monitor_thread = threading.Thread(target=self._monitor_loop, name="port-monitor", daemon=True)
        self._log_thread.start()
        self._monitor_thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._log_thread:
            self._log_thread.join(timeout=2)
        if self._monitor_thread:
            self._monitor_thread.join(timeout=2)
        with self._lock:
            self.logger.flush_partial()
            self.logger.close()
            close_quietly(self._relay_serial)
            close_quietly(self._log_serial)
            self._relay_serial = None
            self._log_serial = None

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "ok": True,
                "relay": dict(self._status["relay"]),
                "uart_log": dict(self._status["uart_log"]),
                "logger": {
                    "path": self.logger.current_path(),
                    "mode": self.logger.mode(),
                    "retain_days": self.config["logger"]["retain_days"],
                },
                "http": dict(self.config["http"]),
            }

    def get_config(self) -> Dict[str, Any]:
        with self._lock:
            return self.config

    def apply_config(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        saved = save_config(raw)
        new_config = load_config(saved)
        with self._lock:
            old_port = self.config["http"]["port"]
            self.logger.flush_partial()
            close_quietly(self._relay_serial)
            close_quietly(self._log_serial)
            self._relay_serial = None
            self._log_serial = None
            self.config = new_config
            self.logger.configure(self.config["logger"])
            self._open_roles_locked()
            self.http_restart_required = new_config["http"]["port"] != old_port
        return {
            "ok": True,
            "config": new_config,
            "restart_required": self.http_restart_required,
        }

    def list_ports(self) -> Dict[str, Any]:
        return {"ok": True, "ports": list_serial_ports()}

    def relay_action(self, channel: int, action: str, feedback: Optional[bool], timeout_ms: Optional[int]) -> Dict[str, Any]:
        with self._lock:
            relay_cfg = self.config["relay"]
            channel_count = int(relay_cfg["channel_count"])
            if not 1 <= channel <= channel_count:
                raise ValueError("通道号超出配置范围")
            channel_map = relay_cfg["channels"][channel - 1]
            use_feedback = relay_cfg["default_feedback"] if feedback is None else bool(feedback)
            wait_ms = int(relay_cfg["timeout_ms"] if timeout_ms is None else timeout_ms)
            if action == "query":
                operation = OP_QUERY
                use_feedback = True
            elif action in ("no", "nc"):
                means = channel_map["no_means"] if action == "no" else channel_map["nc_means"]
                if means == "open":
                    operation = OP_OPEN_FEEDBACK if use_feedback else OP_OPEN
                else:
                    operation = OP_CLOSE_FEEDBACK if use_feedback else OP_CLOSE
            else:
                raise ValueError("不支持的继电器动作")
            if not self._status["relay"]["connected"] or self._relay_serial is None:
                raise RuntimeError("继电器串口未连接")
            serial_handle = self._relay_serial

        with self._relay_lock:
            frame = build_frame(channel, operation)
            serial_handle.reset_input_buffer()
            serial_handle.write(frame)
            serial_handle.flush()
            if not use_feedback:
                return {
                    "ok": True,
                    "channel": channel,
                    "action": action,
                    "feedback": False,
                    "request": frame.hex(" ").upper(),
                }
            deadline = time.time() + (wait_ms / 1000.0)
            response = bytearray()
            while len(response) < 4 and time.time() < deadline:
                chunk = serial_handle.read(4 - len(response))
                if chunk:
                    response.extend(chunk)
            if len(response) < 4:
                raise TimeoutError("等待继电器反馈超时")
            resp_channel, state = parse_feedback(bytes(response))
            if resp_channel != channel:
                raise ValueError("反馈通道与请求通道不一致")
            protocol_state = protocol_state_name(state)
            return {
                "ok": True,
                "channel": channel,
                "action": action,
                "feedback": True,
                "request": frame.hex(" ").upper(),
                "response": bytes(response).hex(" ").upper(),
                "protocol_state": protocol_state,
                "state": discussion_state(channel_map, protocol_state),
            }

    def switch_log_file(self, path: str) -> Dict[str, Any]:
        with self._lock:
            current = self.logger.switch_custom(path)
            self.config["logger"]["mode"] = "custom"
            self.config["logger"]["custom_path"] = current
            save_config(self.config)
            return {"ok": True, "path": current, "mode": "custom"}

    def live_lines(self, after: int = 0) -> Dict[str, Any]:
        return self.live.snapshot(after)

    def restore_default_log_file(self) -> Dict[str, Any]:
        with self._lock:
            current = self.logger.switch_default()
            self.config["logger"]["mode"] = "default"
            self.config["logger"]["custom_path"] = ""
            save_config(self.config)
            return {"ok": True, "path": current, "mode": "default"}

    def _monitor_loop(self) -> None:
        while not self._stop.wait(2.0):
            with self._lock:
                self._ensure_role_locked("relay")
                self._ensure_role_locked("uart_log")
                if self.logger.mode() == "default":
                    self.logger.configure(self.config["logger"]) if self._day_changed() else None

    def _day_changed(self) -> bool:
        path = self.logger.current_path()
        if self.config["logger"]["mode"] != "default":
            return False
        from datetime import date

        return (not path) or (not path.endswith("%s.log" % date.today().isoformat()))

    def _log_loop(self) -> None:
        while not self._stop.is_set():
            handle = None
            with self._lock:
                handle = self._log_serial
            if handle is None:
                time.sleep(0.2)
                continue
            try:
                chunk = handle.read(256)
            except Exception as exc:
                with self._lock:
                    self._mark_disconnected_locked("uart_log", str(exc))
                    self.logger.flush_partial()
                continue
            if chunk:
                self.logger.feed(chunk)

    def _open_roles_locked(self) -> None:
        self._open_role_locked("relay")
        self._open_role_locked("uart_log")

    def _ensure_role_locked(self, role: str) -> None:
        status = self._status[role]
        handle = self._relay_serial if role == "relay" else self._log_serial
        if status["connected"] and handle is not None:
            if device_exists(status["device"]):
                return
            self._mark_disconnected_locked(role, "设备已断开")
        if not status["connected"]:
            self._open_role_locked(role)

    def _open_role_locked(self, role: str) -> None:
        port_cfg = port_by_role(self.config, role)
        if port_cfg is None or not port_cfg.get("device"):
            self._status[role] = self._empty_port_status(role)
            self._status[role]["error"] = "未配置串口"
            return
        device = port_cfg["device"]
        self._status[role] = {
            "role": role,
            "device": device,
            "baudrate": port_cfg["baudrate"],
            "connected": False,
            "error": "",
        }
        if not device_exists(device):
            self._status[role]["error"] = "未连接"
            return
        try:
            handle = open_serial(port_cfg, timeout=0.2)
        except Exception as exc:
            self._status[role]["error"] = str(exc)
            return
        if role == "relay":
            self._relay_serial = handle
        else:
            self._log_serial = handle
        self._status[role]["connected"] = True
        self._status[role]["error"] = ""

    def _mark_disconnected_locked(self, role: str, reason: str) -> None:
        if role == "relay":
            close_quietly(self._relay_serial)
            self._relay_serial = None
        else:
            close_quietly(self._log_serial)
            self._log_serial = None
        self._status[role]["connected"] = False
        self._status[role]["error"] = reason or "未连接"

    @staticmethod
    def _empty_port_status(role: str) -> Dict[str, Any]:
        return {
            "role": role,
            "device": "",
            "baudrate": 0,
            "connected": False,
            "error": "未连接",
        }
