"""Start, stop, and query the controller service."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict
from urllib.error import URLError
from urllib.request import Request, urlopen

from .config import load_config
from .paths import PROJECT_DIR, pid_path, runtime_dir


UNIT_NAME = "smart-com-controller"
UNIT_FILE = Path("/etc/systemd/system/smart-com-controller.service")


def using_systemd() -> bool:
    return os.name != "nt" and shutil.which("systemctl") is not None and UNIT_FILE.exists()


def _run_systemctl(action: str) -> subprocess.CompletedProcess:
    command = ["systemctl", action, UNIT_NAME]
    if os.geteuid() != 0:
        command = ["sudo", "-n", "systemctl", action, UNIT_NAME]
    return subprocess.run(command, capture_output=True, text=True)


def _health_ok() -> bool:
    config = load_config()
    url = "http://127.0.0.1:%s/api/health" % config["http"]["port"]
    try:
        request = Request(url, headers={"X-Smart-Com-Client": "gui"})
        with urlopen(request, timeout=0.6) as response:
            return response.status == 200
    except (URLError, OSError, TimeoutError):
        return False


def _read_pid() -> int:
    try:
        return int(pid_path().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        result = subprocess.run(
            ["tasklist", "/FI", "PID eq %d" % pid],
            capture_output=True,
            text=True,
        )
        return str(pid) in result.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def status() -> Dict[str, object]:
    if using_systemd():
        result = subprocess.run(
            ["systemctl", "is-active", UNIT_NAME],
            capture_output=True,
            text=True,
        )
        state = (result.stdout or result.stderr or "").strip() or "unknown"
        mapping = {
            "active": "running",
            "inactive": "stopped",
            "failed": "failed",
            "activating": "starting",
        }
        return {
            "ok": True,
            "mode": "systemd",
            "state": mapping.get(state, state),
            "detail": state,
            "api_reachable": _health_ok(),
        }

    pid = _read_pid()
    alive = _pid_alive(pid)
    reachable = _health_ok()
    if reachable:
        state = "running"
    elif alive:
        state = "starting"
    else:
        state = "stopped"
    return {
        "ok": True,
        "mode": "process",
        "state": state,
        "pid": pid if alive else 0,
        "api_reachable": reachable,
    }


def start() -> Dict[str, object]:
    current = status()
    if current.get("state") == "running" and current.get("api_reachable"):
        return current
    if using_systemd():
        result = _run_systemctl("start")
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "启动失败").strip())
    else:
        runtime_dir().mkdir(parents=True, exist_ok=True)
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        subprocess.Popen(
            [sys.executable, "-m", "smart_com_controller.service"],
            cwd=str(PROJECT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            start_new_session=(os.name != "nt"),
        )
    for _ in range(20):
        time.sleep(0.2)
        if _health_ok():
            return status()
    current = status()
    if current.get("state") == "failed":
        raise RuntimeError("服务启动失败")
    raise RuntimeError("服务已发出启动命令，但 API 尚未就绪")


def stop() -> Dict[str, object]:
    if using_systemd():
        result = _run_systemctl("stop")
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "停止失败").strip())
        return status()

    pid = _read_pid()
    if pid and _pid_alive(pid):
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, text=True)
        else:
            os.kill(pid, 15)
        for _ in range(20):
            time.sleep(0.1)
            if not _pid_alive(pid):
                break
    try:
        if pid_path().exists():
            pid_path().unlink()
    except OSError:
        pass
    return status()


def restart() -> Dict[str, object]:
    stop()
    time.sleep(0.3)
    return start()
