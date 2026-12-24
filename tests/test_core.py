import logging
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from smart_com_controller.log_writer import format_timestamp, retention_cutoff as uart_retention_cutoff
from smart_com_controller.relay_protocol import build_frame, parse_feedback
from smart_com_controller import service_log
from smart_com_controller.log_writer import LogWriter
from smart_com_controller.uart_live import UART_LIVE_LINE_LIMIT, UartLiveBuffer
from smart_com_controller.service_log import (
    SERVICE_LOG_RETAIN_DAYS,
    ServiceLogFormatter,
    cleanup_service_logs,
    log_path,
    retention_cutoff as service_retention_cutoff,
)


class ProtocolTests(unittest.TestCase):
    def test_known_frames(self):
        self.assertEqual(build_frame(1, 0x01).hex().upper(), "A00101A2")
        self.assertEqual(build_frame(1, 0x00).hex().upper(), "A00100A1")
        self.assertEqual(build_frame(1, 0x03).hex().upper(), "A00103A4")
        self.assertEqual(build_frame(4, 0x05).hex().upper(), "A00405A9")

    def test_feedback_parse(self):
        channel, state = parse_feedback(bytes.fromhex("A00101A2"))
        self.assertEqual(channel, 1)
        self.assertEqual(state, 0x01)


class LogRuleTests(unittest.TestCase):
    def test_timestamp_format(self):
        stamp = format_timestamp(datetime(2026, 12, 24, 10, 1, 2, 345000))
        self.assertEqual(stamp, "[PC: 2026:12:24 10:01:02:345]")

    def test_retention_keeps_recent_days(self):
        cutoff = uart_retention_cutoff(date(2026, 12, 24), 30)
        self.assertEqual(cutoff, date(2026, 11, 25))
        self.assertIsNone(uart_retention_cutoff(date(2026, 12, 24), 0))


class ServiceLogTests(unittest.TestCase):
    def test_retain_days_are_internal_default(self):
        self.assertEqual(SERVICE_LOG_RETAIN_DAYS, 30)
        self.assertEqual(service_retention_cutoff(date(2026, 12, 24)), date(2026, 11, 25))

    def test_daily_file_name(self):
        path = log_path("web", date(2026, 12, 24))
        self.assertEqual(path.name, "web-2026-12-24.log")
        self.assertEqual(log_path("controller", date(2026, 12, 24)).name, "controller-2026-12-24.log")

    def test_cleanup_deletes_files_older_than_thirty_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            keep = directory / "web-2026-11-25.log"
            drop = directory / "web-2026-11-24.log"
            keep.write_text("keep\n", encoding="utf-8")
            drop.write_text("drop\n", encoding="utf-8")
            original = service_log.log_directory
            service_log.log_directory = lambda: directory
            try:
                cleanup_service_logs(date(2026, 12, 24))
            finally:
                service_log.log_directory = original
            self.assertTrue(keep.exists())
            self.assertFalse(drop.exists())

    def test_formatter_keeps_pc_timestamp(self):
        record = logging.LogRecord(
            name="smart_com.service.web",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Web 服务已开启",
            args=(),
            exc_info=None,
        )
        record.created = datetime(2026, 12, 24, 10, 1, 2, 345000).timestamp()
        record.msecs = 345
        text = ServiceLogFormatter().format(record)
        self.assertEqual(text, "[PC: 2026:12:24 10:01:02:345] Web 服务已开启")


class UartLiveTests(unittest.TestCase):
    def test_display_limit_matches_requested_buffer(self):
        self.assertEqual(UART_LIVE_LINE_LIMIT, 1024 * 100)

    def test_buffer_drops_oldest_display_lines_only(self):
        buffer = UartLiveBuffer(limit=3)
        for index in range(5):
            buffer.append("line-%s" % index)
        snapshot = buffer.snapshot(0)
        self.assertEqual(snapshot["lines"], ["line-2", "line-3", "line-4"])
        self.assertEqual(snapshot["buffered"], 3)
        later = buffer.snapshot(4)
        self.assertEqual(later["lines"], ["line-4"])

    def test_live_callback_does_not_block_file_write(self):
        seen = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "uart.log"
            writer = LogWriter(on_line=seen.append)
            writer.configure(
                {
                    "directory": tmp,
                    "mode": "custom",
                    "custom_path": str(path),
                    "encoding": "utf-8",
                    "retain_days": 0,
                }
            )
            writer.feed(b"hello uart\n")
            writer.close()
            text = path.read_text(encoding="utf-8")
        self.assertIn("hello uart", text)
        self.assertEqual(len(seen), 1)
        self.assertIn("hello uart", seen[0])


if __name__ == "__main__":
    unittest.main()
