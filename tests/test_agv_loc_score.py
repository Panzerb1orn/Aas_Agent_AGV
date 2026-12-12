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
        service._battery_charge_idshort = "Info.battery_charge"
        service._agv_status_idshort = "Info.agv_status"
        service._loc_score_idshort = "Info.loc_score"
        service.amr = Mock()
        service.amr.inputs = SimpleNamespace(inputList=[])
        service.amr.status = SimpleNamespace(
            aramStatus="idle",
            stateOfCharge=78,
            location=(1, 2, 3),
            loc_score=95.6,
            temperature=25,
        )
        service._battery_level_lock = threading.Lock()
        service._battery_level = None

        self.assertEqual(service.check_status(), 78)

        service._agv_client.set_value.assert_any_call("Info.loc_score", 96)
        service._agv_client.set_value.assert_any_call("Info.agv_status", "idle")
        service.update_battery_charge()
        service._agv_client.set_value.assert_any_call("Info.battery_charge", 78)

    def test_zero_localization_score_is_uploaded_as_an_integer(self):
        service = AGVService.__new__(AGVService)
        service._logger = Mock()
        service._config = Mock(robot_enabled=True)
        service._agv_client = Mock()
        service._agv_client.set_value.return_value = True
        service._loc_score_idshort = "Info.loc_score"

        service.update_loc_score(0.0)

        service._agv_client.set_value.assert_called_once_with("Info.loc_score", 0)


if __name__ == "__main__":
    unittest.main()
