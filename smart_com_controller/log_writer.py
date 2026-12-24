"""UART log file writer with timestamps, rotation, and retention."""

from __future__ import annotations

import os
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Optional


DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.log$")


def format_timestamp(moment: Optional[datetime] = None) -> str:
    moment = moment or datetime.now()
    millis = moment.microsecond // 1000
    return moment.strftime("[PC: %Y:%m:%d %H:%M:%S:") + "%03d]" % millis


def default_log_path(directory: str, day: Optional[date] = None) -> Path:
    day = day or date.today()
    return Path(directory) / ("%s.log" % day.isoformat())


def retention_cutoff(today: date, retain_days: int) -> Optional[date]:
    if retain_days <= 0:
        return None
    return today - timedelta(days=retain_days - 1)


class LogWriter:
    def __init__(self, on_line: Optional[Callable[[str], None]] = None) -> None:
        self._lock = threading.RLock()
        self._config: Dict[str, Any] = {}
        self._buffer = bytearray()
        self._handle = None
        self._current_path: Optional[Path] = None
        self._current_day: Optional[date] = None
        self._on_line = on_line

    def configure(self, logger_cfg: Dict[str, Any]) -> None:
        with self._lock:
            self._flush_partial_locked()
            self._close_locked()
            self._config = dict(logger_cfg)
            self._open_current_locked()
            self.cleanup_locked()

    def current_path(self) -> str:
        with self._lock:
            return str(self._current_path) if self._current_path else ""

    def mode(self) -> str:
        with self._lock:
            return str(self._config.get("mode", "default"))

    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        with self._lock:
            self._rotate_if_needed_locked()
            self._buffer.extend(chunk)
            while True:
                index = self._buffer.find(b"\n")
                if index < 0:
                    break
                raw = bytes(self._buffer[:index])
                del self._buffer[: index + 1]
                if raw.endswith(b"\r"):
                    raw = raw[:-1]
                self._write_line_locked(raw)

    def flush_partial(self) -> None:
        with self._lock:
            self._flush_partial_locked()

    def switch_custom(self, path: str) -> str:
        target = Path(path)
        if not path or not target.is_absolute():
            raise ValueError("日志路径必须是绝对路径")
        with self._lock:
            self._flush_partial_locked()
            self._close_locked()
            self._config["mode"] = "custom"
            self._config["custom_path"] = str(target)
            self._open_path_locked(target)
            return str(self._current_path)

    def switch_default(self) -> str:
        with self._lock:
            self._flush_partial_locked()
            self._close_locked()
            self._config["mode"] = "default"
            self._config["custom_path"] = ""
            self._open_current_locked()
            self.cleanup_locked()
            return str(self._current_path) if self._current_path else ""

    def snapshot_config(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._config)

    def close(self) -> None:
        with self._lock:
            self._flush_partial_locked()
            self._close_locked()

    def cleanup_locked(self) -> None:
        retain_days = int(self._config.get("retain_days", 30))
        cutoff = retention_cutoff(date.today(), retain_days)
        if cutoff is None:
            return
        directory = Path(self._config.get("directory") or ".")
        if not directory.exists():
            return
        current = self._current_path.resolve() if self._current_path else None
        for item in directory.iterdir():
            if not item.is_file():
                continue
            match = DATE_FILE_RE.match(item.name)
            if not match:
                continue
            try:
                file_day = datetime.strptime(match.group(1), "%Y-%m-%d").date()
            except ValueError:
                continue
            if file_day < cutoff:
                if current and item.resolve() == current:
                    continue
                try:
                    item.unlink()
                except OSError:
                    pass

    def _rotate_if_needed_locked(self) -> None:
        if self._config.get("mode") != "default":
            return
        today = date.today()
        if self._current_day != today:
            self._flush_partial_locked()
            self._close_locked()
            self._open_current_locked()
            self.cleanup_locked()

    def _open_current_locked(self) -> None:
        if self._config.get("mode") == "custom" and self._config.get("custom_path"):
            self._open_path_locked(Path(self._config["custom_path"]))
            self._current_day = None
            return
        directory = Path(self._config.get("directory") or ".")
        directory.mkdir(parents=True, exist_ok=True)
        today = date.today()
        self._open_path_locked(default_log_path(str(directory), today))
        self._current_day = today

    def _open_path_locked(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = path.open("a", encoding="utf-8", newline="\n")
        self._current_path = path

    def _write_line_locked(self, raw: bytes) -> None:
        encoding = self._config.get("encoding") or "utf-8"
        text = raw.decode(encoding, errors="replace")
        line = "%s %s\n" % (format_timestamp(), text)
        if self._handle is None:
            self._open_current_locked()
        self._handle.write(line)
        self._handle.flush()
        try:
            os.fsync(self._handle.fileno())
        except OSError:
            pass
        if self._on_line is not None:
            try:
                self._on_line(line)
            except Exception:
                pass

    def _flush_partial_locked(self) -> None:
        if not self._buffer:
            return
        raw = bytes(self._buffer)
        self._buffer.clear()
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if raw:
            self._write_line_locked(raw)

    def _close_locked(self) -> None:
        if self._handle is not None:
            try:
                self._handle.flush()
                self._handle.close()
            except Exception:
                pass
        self._handle = None
        self._current_path = None
