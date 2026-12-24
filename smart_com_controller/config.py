"""Load, validate, and persist configuration."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .paths import PROJECT_DIR, config_path


VALID_ROLES = ("relay", "uart_log", "disabled")
VALID_RETAIN_DAYS = (0, 1, 7, 14, 30)
VALID_PARITY = ("N", "E", "O")


def default_log_directory() -> str:
    if os.name == "nt":
        return str(PROJECT_DIR / "runtime" / "logs")
    return "/var/log/smart-com"


def default_config() -> Dict[str, Any]:
    relay_device = "COM1" if os.name == "nt" else "/dev/ttyUSB0"
    log_device = "COM2" if os.name == "nt" else "/dev/ttyUSB1"
    return {
        "http": {"host": "127.0.0.1", "port": 18092},
        "gui": {"host": "127.0.0.1", "port": 18093},
        "ports": [
            {
                "id": "port-a",
                "device": relay_device,
                "role": "relay",
                "baudrate": 9600,
                "bytesize": 8,
                "parity": "N",
                "stopbits": 1,
            },
            {
                "id": "port-b",
                "device": log_device,
                "role": "uart_log",
                "baudrate": 115200,
                "bytesize": 8,
                "parity": "N",
                "stopbits": 1,
            },
        ],
        "relay": {
            "channel_count": 1,
            "default_feedback": True,
            "timeout_ms": 1000,
            "channels": [{"channel": 1, "no_means": "open", "nc_means": "close"}],
        },
        "logger": {
            "directory": default_log_directory(),
            "filename_pattern": "YYYY-MM-DD.log",
            "mode": "default",
            "custom_path": "",
            "encoding": "utf-8",
            "retain_days": 30,
        },
    }


def _as_int(value: Any, name: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("%s 必须是整数" % name) from exc


def normalize_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    base = default_config()
    data = copy.deepcopy(base)
    if not isinstance(raw, dict):
        raise ValueError("配置必须是 JSON 对象")

    http = raw.get("http") or {}
    gui = raw.get("gui") or {}
    data["http"]["port"] = _as_int(http.get("port", data["http"]["port"]), "HTTP 端口")
    data["gui"]["port"] = _as_int(gui.get("port", data["gui"]["port"]), "GUI 端口")
    data["http"]["host"] = "127.0.0.1"
    data["gui"]["host"] = "127.0.0.1"
    if not (1 <= data["http"]["port"] <= 65535 and 1 <= data["gui"]["port"] <= 65535):
        raise ValueError("端口必须在 1 到 65535 之间")
    if data["http"]["port"] == data["gui"]["port"]:
        raise ValueError("服务端口和 GUI 端口不能相同")

    ports_in = raw.get("ports", data["ports"])
    if not isinstance(ports_in, list) or not ports_in:
        raise ValueError("ports 必须是非空数组")

    ports: List[Dict[str, Any]] = []
    seen_devices = set()
    seen_roles = set()
    for index, item in enumerate(ports_in):
        if not isinstance(item, dict):
            raise ValueError("ports[%d] 必须是对象" % index)
        role = str(item.get("role", "disabled"))
        if role not in VALID_ROLES:
            raise ValueError("不支持的角色: %s" % role)
        device = str(item.get("device", "")).strip()
        if role != "disabled" and not device:
            raise ValueError("角色 %s 必须指定设备路径" % role)
        if device:
            key = device.lower() if os.name == "nt" else device
            if key in seen_devices:
                raise ValueError("同一个串口不能分配给多个角色: %s" % device)
            seen_devices.add(key)
        if role in ("relay", "uart_log"):
            if role in seen_roles:
                raise ValueError("角色 %s 只能绑定一个串口" % role)
            seen_roles.add(role)
        parity = str(item.get("parity", "N")).upper()
        if parity not in VALID_PARITY:
            raise ValueError("校验位只支持 N、E、O")
        ports.append(
            {
                "id": str(item.get("id") or "port-%d" % (index + 1)),
                "device": device,
                "role": role,
                "baudrate": _as_int(item.get("baudrate", 9600), "波特率"),
                "bytesize": _as_int(item.get("bytesize", 8), "数据位"),
                "parity": parity,
                "stopbits": _as_int(item.get("stopbits", 1), "停止位"),
            }
        )
        if ports[-1]["baudrate"] <= 0:
            raise ValueError("波特率必须大于 0")
        if ports[-1]["bytesize"] not in (5, 6, 7, 8):
            raise ValueError("数据位只支持 5 到 8")
        if ports[-1]["stopbits"] not in (1, 2):
            raise ValueError("停止位只支持 1 或 2")
    data["ports"] = ports

    relay_in = raw.get("relay") or {}
    channel_count = _as_int(relay_in.get("channel_count", 1), "通道数")
    if not 1 <= channel_count <= 254:
        raise ValueError("通道数必须在 1 到 254 之间")
    timeout_ms = _as_int(relay_in.get("timeout_ms", 1000), "反馈超时")
    if timeout_ms <= 0:
        raise ValueError("反馈超时必须大于 0")
    existing = {}
    for item in relay_in.get("channels") or []:
        if isinstance(item, dict) and "channel" in item:
            existing[int(item["channel"])] = item
    channels = []
    for channel in range(1, channel_count + 1):
        item = existing.get(channel, {})
        no_means = str(item.get("no_means", "open"))
        nc_means = str(item.get("nc_means", "close"))
        if no_means not in ("open", "close") or nc_means not in ("open", "close"):
            raise ValueError("通道映射只支持 open 或 close")
        channels.append({"channel": channel, "no_means": no_means, "nc_means": nc_means})
    data["relay"] = {
        "channel_count": channel_count,
        "default_feedback": bool(relay_in.get("default_feedback", True)),
        "timeout_ms": timeout_ms,
        "channels": channels,
    }

    logger_in = raw.get("logger") or {}
    retain_days = _as_int(logger_in.get("retain_days", 30), "日志保留天数")
    if retain_days not in VALID_RETAIN_DAYS:
        raise ValueError("日志保留天数只支持 0、1、7、14、30")
    mode = str(logger_in.get("mode", "default"))
    if mode not in ("default", "custom"):
        raise ValueError("日志模式只支持 default 或 custom")
    custom_path = str(logger_in.get("custom_path", "")).strip()
    if mode == "custom" and not custom_path:
        raise ValueError("自定义日志模式必须提供路径")
    directory = str(logger_in.get("directory") or default_log_directory()).strip()
    data["logger"] = {
        "directory": directory,
        "filename_pattern": "YYYY-MM-DD.log",
        "mode": mode,
        "custom_path": custom_path,
        "encoding": str(logger_in.get("encoding") or "utf-8"),
        "retain_days": retain_days,
    }
    return data


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    target = path or config_path()
    if not target.exists():
        data = default_config()
        save_config(data, target)
        return data
    with target.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return normalize_config(raw)


def save_config(data: Dict[str, Any], path: Optional[Path] = None) -> Path:
    target = path or config_path()
    normalized = normalize_config(data)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(normalized, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    tmp.replace(target)
    return target


def port_by_role(config: Dict[str, Any], role: str) -> Optional[Dict[str, Any]]:
    for item in config.get("ports", []):
        if item.get("role") == role:
            return item
    return None
