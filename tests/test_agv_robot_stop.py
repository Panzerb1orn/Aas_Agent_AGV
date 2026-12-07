"""Tests for the AAS-controlled AGV stop flag."""

import threading
import unittest
from unittest.mock import Mock

from aas_agent.services.AGV_service.AGV_service import AGVService


class AGVRobotStopTests(unittest.TestCase):
    def make_service(self, stop_value):
        service = AGVService.__new__(AGVService)
        service._logger = Mock()
        service._config = Mock(robot_enabled=True)
        service._agv_client = Mock()
        service._agv_client.get_value.return_value = stop_value
        service._robot_stop_idshort = "Actions.robot_stop"
        service._robot_stop_lock = threading.Lock()
        service._robot_command_lock = threading.Lock()
        service._robot_stop = None
        service._battery_level_lock = threading.Lock()
        service._battery_level = 90
        service._current_supply = 0
        service._min_supply = 1
        service._min_battery_allowed = 10
        service._dispatch_sent = False
        service._charging_sent = False
        service._robot_status = "moving"
        service._replenishment_goal = "ProductionStorage"
        service.amr = Mock()
        return service

    def test_true_sends_stop_and_blocks_dispatch_until_false(self):
        service = self.make_service("true")

        self.assertTrue(service.update_robot_stop())
        service.amr.stop.assert_called_once_with()
        service.check_and_dispatch()
        service.check_and_charge()
        service.amr.queuePickup.assert_not_called()
        service.amr.dock.assert_not_called()

        service._agv_client.get_value.return_value = "false"
        self.assertFalse(service.update_robot_stop())
        service.amr.queuePickup.assert_called_once_with("ProductionStorage")

    def test_unavailable_flag_fails_closed(self):
        service = self.make_service(None)

        self.assertIsNone(service.update_robot_stop())
        service.check_and_dispatch()
        service.check_and_charge()

        service.amr.stop.assert_not_called()
        service.amr.queuePickup.assert_not_called()
        service.amr.dock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
