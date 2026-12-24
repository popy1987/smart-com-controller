"""Application logs for the GUI process and controller process.

These files are separate from UART capture logs.
Web and Controller logs keep 30 calendar days by default.
Retention is fixed internally and is not exposed as a user setting.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Dict, List

from .paths import service_log_dir


SERVICE_LOG_RETAIN_DAYS = 30
# TimedRotatingFileHandler keeps backupCount rotated files plus the current file.
SERVICE_LOG_BACKUP_COUNT = SERVICE_LOG_RETAIN_DAYS - 1

_LOCK = threading.Lock()
_MAX_READ_BYTES = 200_000
_LOGGERS: Dict[str, logging.Logger] = {}


class ServiceLogFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        moment = datetime.fromtimestamp(record.created)
        millis = int(record.msecs)
        return moment.strftime("[PC: %Y:%m:%d %H:%M:%S:") + "%03d]" % millis

    def format(self, record):
        return "%s %s" % (self.formatTime(record), record.getMessage())


class ServiceLogHandler(TimedRotatingFileHandler):
    """Daily rotating handler that does not keep the log file open."""

    def _open(self):
        return open(
            self.baseFilename,
            self.mode,
            encoding=self.encoding or "utf-8",
            newline="\n",
        )

    def emit(self, record):
        try:
            if self.shouldRollover(record):
                self.doRollover()
            logging.FileHandler.emit(self, record)
            self.flush()
        except Exception:
            self.handleError(record)
        finally:
            if self.stream:
                try:
                    self.stream.close()
                except Exception:
                    pass
                self.stream = None


def log_path(kind: str) -> Path:
    if kind not in ("web", "controller"):
        raise ValueError("未知日志类型")
    return service_log_dir() / ("%s.log" % kind)


def setup_service_logger(kind: str) -> logging.Logger:
    if kind not in ("web", "controller"):
        raise ValueError("未知日志类型")
    with _LOCK:
        existing = _LOGGERS.get(kind)
        if existing is not None:
            return existing
        path = log_path(kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger("smart_com.service.%s" % kind)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.handlers = []
        handler = ServiceLogHandler(
            str(path),
            when="midnight",
            interval=1,
            backupCount=SERVICE_LOG_BACKUP_COUNT,
            encoding="utf-8",
            utc=False,
        )
        handler.setFormatter(ServiceLogFormatter())
        handler.setLevel(logging.INFO)
        logger.addHandler(handler)
        _LOGGERS[kind] = logger
        return logger


def write_service_log(kind: str, message: str) -> None:
    logger = setup_service_logger(kind)
    logger.info(message)


def _log_files(kind: str) -> List[Path]:
    current = log_path(kind)
    directory = current.parent
    files: List[Path] = []
    if directory.exists():
        files.extend(sorted(directory.glob("%s.log.*" % kind)))
    if current.exists():
        files.append(current)
    return [item for item in files if item.is_file()]


def read_service_log(kind: str) -> str:
    chunks = []
    for path in _log_files(kind):
        try:
            chunks.append(path.read_bytes())
        except OSError:
            continue
    data = b"".join(chunks)
    if len(data) > _MAX_READ_BYTES:
        data = data[-_MAX_READ_BYTES:]
        newline = data.find(b"\n")
        if newline >= 0:
            data = data[newline + 1 :]
    return data.decode("utf-8", errors="replace")
