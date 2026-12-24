"""Application logs for the GUI process and controller process.

These files are separate from UART capture logs.
Web and Controller logs are stored by day and keep 30 calendar days.
Retention is fixed internally and is not exposed as a user setting.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Optional

from .paths import service_log_dir


SERVICE_LOG_RETAIN_DAYS = 30
DATE_FILE_RE = re.compile(r"^(web|controller)-(\d{4}-\d{2}-\d{2})\.log$")
LEGACY_ROTATED_RE = re.compile(r"^(web|controller)\.log\.(\d{4}-\d{2}-\d{2})$")

_LOCK = threading.Lock()
_MAX_READ_BYTES = 200_000
_LOGGERS: Dict[str, logging.Logger] = {}
_MIGRATED = False


class ServiceLogFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        moment = datetime.fromtimestamp(record.created)
        millis = int(record.msecs)
        return moment.strftime("[PC: %Y:%m:%d %H:%M:%S:") + "%03d]" % millis

    def format(self, record):
        return "%s %s" % (self.formatTime(record), record.getMessage())


class DailyServiceLogHandler(logging.Handler):
    """Write one dated file per day and drop files older than the retain window."""

    def __init__(self, kind: str) -> None:
        super().__init__()
        self.kind = kind

    def emit(self, record: logging.LogRecord) -> None:
        try:
            cleanup_service_logs()
            path = log_path(self.kind)
            path.parent.mkdir(parents=True, exist_ok=True)
            line = self.format(record) + "\n"
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
        except Exception:
            self.handleError(record)


def log_directory() -> Path:
    return service_log_dir()


def log_path(kind: str, day: Optional[date] = None) -> Path:
    if kind not in ("web", "controller"):
        raise ValueError("未知日志类型")
    day = day or date.today()
    return log_directory() / ("%s-%s.log" % (kind, day.isoformat()))


def retention_cutoff(today: Optional[date] = None) -> date:
    today = today or date.today()
    return today - timedelta(days=SERVICE_LOG_RETAIN_DAYS - 1)


def _append_file(source: Path, target: Path) -> None:
    if not source.exists() or not source.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    if data:
        with target.open("ab") as handle:
            handle.write(data)
            if not data.endswith(b"\n"):
                handle.write(b"\n")
    source.unlink()


def migrate_legacy_logs() -> None:
    global _MIGRATED
    if _MIGRATED:
        return
    directory = log_directory()
    directory.mkdir(parents=True, exist_ok=True)
    today = date.today()
    for kind in ("web", "controller"):
        _append_file(directory / ("%s.log" % kind), log_path(kind, today))
    for item in list(directory.iterdir()):
        match = LEGACY_ROTATED_RE.match(item.name)
        if not match or not item.is_file():
            continue
        kind, day_text = match.group(1), match.group(2)
        try:
            day = datetime.strptime(day_text, "%Y-%m-%d").date()
        except ValueError:
            continue
        _append_file(item, log_path(kind, day))
    _MIGRATED = True


def cleanup_service_logs(today: Optional[date] = None) -> None:
    directory = log_directory()
    if not directory.exists():
        return
    cutoff = retention_cutoff(today)
    for item in directory.iterdir():
        if not item.is_file():
            continue
        match = DATE_FILE_RE.match(item.name)
        if not match:
            continue
        try:
            file_day = datetime.strptime(match.group(2), "%Y-%m-%d").date()
        except ValueError:
            continue
        if file_day < cutoff:
            try:
                item.unlink()
            except OSError:
                pass


def setup_service_logger(kind: str) -> logging.Logger:
    if kind not in ("web", "controller"):
        raise ValueError("未知日志类型")
    with _LOCK:
        migrate_legacy_logs()
        cleanup_service_logs()
        existing = _LOGGERS.get(kind)
        if existing is not None:
            return existing
        log_directory().mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger("smart_com.service.%s" % kind)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.handlers = []
        handler = DailyServiceLogHandler(kind)
        handler.setFormatter(ServiceLogFormatter())
        handler.setLevel(logging.INFO)
        logger.addHandler(handler)
        _LOGGERS[kind] = logger
        return logger


def write_service_log(kind: str, message: str) -> None:
    logger = setup_service_logger(kind)
    logger.info(message)


def read_service_log(kind: str) -> str:
    path = log_path(kind)
    if not path.exists():
        return ""
    data = path.read_bytes()
    if len(data) > _MAX_READ_BYTES:
        data = data[-_MAX_READ_BYTES:]
        newline = data.find(b"\n")
        if newline >= 0:
            data = data[newline + 1 :]
    return data.decode("utf-8", errors="replace")


def service_log_snapshot() -> Dict[str, str]:
    directory = log_directory()
    return {
        "directory": str(directory.resolve()),
        "web_file": str(log_path("web").resolve()),
        "controller_file": str(log_path("controller").resolve()),
        "web": read_service_log("web"),
        "controller": read_service_log("controller"),
    }
