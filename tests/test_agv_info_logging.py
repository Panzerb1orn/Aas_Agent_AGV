"""Tests for sending AGV log messages to the AAS info property."""

import logging
import unittest
from unittest.mock import Mock

from aas_agent.services.AGV_service.AGV_service import AASInfoLogHandler


class AGVInfoLogHandlerTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.set_value.return_value = True
        self.handler = AASInfoLogHandler(self.client, "info")

    def record(self, level, message):
        return logging.LogRecord(
            name="aas_agent.services.AGV_service.AGV_service",
            level=level,
            pathname=__file__,
            lineno=1,
            msg=message,
            args=(),
            exc_info=None,
        )

    def test_writes_latest_log_message_with_level(self):
        self.handler.emit(self.record(logging.ERROR, "Robot connection failed"))

        self.client.set_value.assert_called_once()
        id_short, value = self.client.set_value.call_args.args
        self.assertEqual(id_short, "info")
        self.assertIn("ERROR: Robot connection failed", value)

    def test_skips_status_already_written_to_agv_status(self):
        self.handler.emit(
            self.record(logging.INFO, "AGV status uploaded: idle")
        )

        self.client.set_value.assert_not_called()


if __name__ == "__main__":
    unittest.main()
