"""Resolve install and development paths."""

from __future__ import annotations

import os
from pathlib import Path


PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
WEB_DIR = PROJECT_DIR / "web"


def config_path() -> Path:
    env = os.environ.get("SMART_COM_CONFIG")
    if env:
        return Path(env)
    system = Path("/etc/smart-com-controller/config.json")
    if system.exists() or (os.name != "nt" and system.parent.exists()):
        return system
    return PROJECT_DIR / "runtime" / "config.json"


def runtime_dir() -> Path:
    env = os.environ.get("SMART_COM_RUNTIME")
    if env:
        return Path(env)
    if os.name != "nt" and Path("/etc/smart-com-controller").exists():
        return Path("/var/lib/smart-com-controller")
    return PROJECT_DIR / "runtime"


def pid_path() -> Path:
    return runtime_dir() / "service.pid"


def gui_pid_path() -> Path:
    return runtime_dir() / "gui.pid"


def service_log_dir() -> Path:
    return runtime_dir() / "service-logs"
