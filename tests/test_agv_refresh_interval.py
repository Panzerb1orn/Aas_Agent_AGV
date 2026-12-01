"""Tests for configuring the AGV battery refresh interval."""

import unittest
from unittest.mock import Mock

from aas_agent.config.AGV_service_config import AGVConfig
from aas_agent.services.AGV_service.AGV_service import AGVService


class AGVRefreshIntervalTests(unittest.TestCase):
    def make_service(self, value, fallback=30):
        service = AGVService.__new__(AGVService)
        service._logger = Mock()
        service._config = Mock()
        service._config.AGV = AGVConfig(Battery_interval_seconds=fallback)
        service._agv_client = Mock()
        service._agv_client.get_value.return_value = value
        return service

    def test_refresh_interval_is_read_from_agv_submodel(self):
        service = self.make_service("12")

        self.assertEqual(service._get_refresh_interval_seconds(), 12)
        service._agv_client.get_value.assert_called_once_with("refresh_intervall")

    def test_missing_or_invalid_refresh_interval_uses_configured_fallback(self):
        for value in (None, "invalid", "0", "-2"):
            with self.subTest(value=value):
                service = self.make_service(value, fallback=45)

                self.assertEqual(service._get_refresh_interval_seconds(), 45)

    def test_default_configured_fallback_is_30_seconds(self):
        self.assertEqual(AGVConfig().Battery_interval_seconds, 30)


if __name__ == "__main__":
    unittest.main()
