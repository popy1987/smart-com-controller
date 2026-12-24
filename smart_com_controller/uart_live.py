"""In-memory UART line buffer for live web display.

This buffer is independent from UART log files. Dropping old display lines
does not change what gets written to disk.
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Deque, Dict, List, Tuple


UART_LIVE_LINE_LIMIT = 1024 * 100


class UartLiveBuffer:
    def __init__(self, limit: int = UART_LIVE_LINE_LIMIT) -> None:
        self._limit = int(limit)
        self._lines: Deque[Tuple[int, str]] = deque(maxlen=self._limit)
        self._seq = 0
        self._lock = threading.Lock()

    def append(self, line: str) -> None:
        text = line.rstrip("\r\n")
        with self._lock:
            self._seq += 1
            self._lines.append((self._seq, text))

    def snapshot(self, after: int = 0) -> Dict[str, object]:
        with self._lock:
            oldest = self._lines[0][0] if self._lines else self._seq
            lines: List[str] = [text for seq, text in self._lines if seq > after]
            gap = bool(self._lines) and after > 0 and after < oldest - 1
            return {
                "ok": True,
                "lines": lines,
                "next": self._seq,
                "oldest": oldest,
                "buffered": len(self._lines),
                "limit": self._limit,
                "gap": gap,
            }
