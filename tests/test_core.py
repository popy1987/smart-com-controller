import logging
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from smart_com_controller.log_writer import format_timestamp, retention_cutoff
from smart_com_controller.relay_protocol import build_frame, parse_feedback
from smart_com_controller.service_log import (
    SERVICE_LOG_BACKUP_COUNT,
    SERVICE_LOG_RETAIN_DAYS,
    ServiceLogFormatter,
    ServiceLogHandler,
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
        cutoff = retention_cutoff(date(2026, 12, 24), 30)
        self.assertEqual(cutoff, date(2026, 11, 25))
        self.assertIsNone(retention_cutoff(date(2026, 12, 24), 0))


class ServiceLogTests(unittest.TestCase):
    def test_retain_days_are_internal_default(self):
        self.assertEqual(SERVICE_LOG_RETAIN_DAYS, 30)
        self.assertEqual(SERVICE_LOG_BACKUP_COUNT, 29)

    def test_handler_rotates_daily_and_keeps_thirty_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "web.log"
            handler = ServiceLogHandler(
                str(path),
                when="midnight",
                interval=1,
                backupCount=SERVICE_LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            try:
                self.assertEqual(handler.when, "MIDNIGHT")
                self.assertEqual(handler.backupCount, 29)
            finally:
                handler.close()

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


if __name__ == "__main__":
    unittest.main()
