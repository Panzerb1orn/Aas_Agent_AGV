"""Tests for sending AGV log messages to the AAS info property."""

import logging
import unittest
from unittest.mock import Mock

from aas_agent.services.AGV_service.AGV_service import AASInfoLogHandler


class AGVInfoLogHandlerTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.set_value.return_value = True
        self.client.get_value.return_value = ""
        self.handler = AASInfoLogHandler(self.client, "Info.info")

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

    def test_appends_log_message_with_level(self):
        self.handler.emit(self.record(logging.ERROR, "Robot connection failed"))

        self.client.set_value.assert_called_once()
        id_short, value = self.client.set_value.call_args.args
        self.assertEqual(id_short, "Info.info")
        self.assertIn("ERROR: Robot connection failed", value)

    def test_keeps_only_the_latest_100_messages(self):
        for index in range(105):
            self.handler.emit(self.record(logging.INFO, f"message {index}"))

        history = self.client.set_value.call_args.args[1].splitlines()
        self.assertEqual(len(history), 100)
        self.assertIn("message 5", history[0])
        self.assertIn("message 104", history[-1])

    def test_restores_existing_history_from_aas(self):
        self.client.get_value.return_value = "older message\nrecent message"
        handler = AASInfoLogHandler(self.client, "Info.info")

        handler.emit(self.record(logging.INFO, "new message"))

        history = self.client.set_value.call_args.args[1].splitlines()
        self.assertEqual(len(history), 3)
        self.assertEqual(history[:2], ["older message", "recent message"])
        self.assertIn("new message", history[-1])

    def test_skips_status_already_written_to_agv_status(self):
        self.handler.emit(
            self.record(logging.INFO, "AGV status uploaded: idle")
        )

        self.client.set_value.assert_not_called()


if __name__ == "__main__":
    unittest.main()
