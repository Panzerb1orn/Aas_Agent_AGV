"""Tests for uploading the AGV localization score."""

import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from aas_agent.services.AGV_service.AGV_service import AGVService


class AGVLocScoreTests(unittest.TestCase):
    def test_battery_status_refresh_uploads_localization_score(self):
        service = AGVService.__new__(AGVService)
        service._logger = Mock()
        service._config = Mock(robot_enabled=True)
        service._agv_client = Mock()
        service._agv_client.set_value.return_value = True
        service.amr = Mock()
        service.amr.inputs = SimpleNamespace(inputList=[])
        service.amr.status = SimpleNamespace(
            aramStatus="idle",
            stateOfCharge=78,
            location=(1, 2, 3),
            loc_score=0.95,
            temperature=25,
        )
        service._battery_level_lock = threading.Lock()
        service._battery_level = None

        self.assertEqual(service.check_status(), 78)

        service._agv_client.set_value.assert_any_call("loc_score", 0.95)


if __name__ == "__main__":
    unittest.main()
