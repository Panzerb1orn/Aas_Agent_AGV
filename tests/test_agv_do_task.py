"""Tests for commands supplied through the AAS do_task property."""

import json
import threading
import unittest
from unittest.mock import Mock

from aas_agent.services.AGV_service.AGV_service import AGVService


class AGVDoTaskTests(unittest.TestCase):
    def make_service(self, command, robot_stop=False):
        service = AGVService.__new__(AGVService)
        service._logger = Mock()
        service._config = Mock(robot_enabled=True)
        service._agv_client = Mock()
        service._agv_client.get_value.return_value = json.dumps(command)
        service._do_task_idshort = "Actions.do_task"
        service._robot_stop_lock = threading.Lock()
        service._robot_command_lock = threading.Lock()
        service._robot_stop = robot_stop
        service.amr = Mock()
        return service

    def test_dispatches_each_supported_robot_command(self):
        commands = (
            (
                {"command": "doTask", "task": "Pick", "attributes": "load=1"},
                "doTask",
                ("Pick", "load=1"),
            ),
            ({"command": "dock"}, "dock", ()),
            ({"command": "undock"}, "undock", ()),
        )
        for value, method, args in commands:
            with self.subTest(method=method):
                service = self.make_service(value)

                service.update_do_task()

                getattr(service.amr, method).assert_called_once_with(*args)

    def test_command_is_blocked_while_robot_stop_is_active(self):
        service = self.make_service({"command": "undock"}, robot_stop=True)

        service.update_do_task()

        service.amr.undock.assert_not_called()

    def test_invalid_command_is_not_sent(self):
        service = self.make_service({"command": "move"})

        service.update_do_task()

        service.amr.doTask.assert_not_called()
        service.amr.dock.assert_not_called()
        service.amr.undock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
