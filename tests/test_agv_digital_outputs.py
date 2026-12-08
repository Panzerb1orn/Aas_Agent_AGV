"""Tests for applying AAS digital outputs to the robot."""

import threading
import unittest
from unittest.mock import MagicMock, Mock, call

from aas_agent.services.AGV_service.AGV_service import AGVService


class AGVDigitalOutputTests(unittest.TestCase):
    def make_service(self, value, robot_stop=False):
        service = AGVService.__new__(AGVService)
        service._config = Mock(robot_enabled=True)
        service._logger = Mock()
        service._agv_client = Mock()
        service._agv_client.get_value.return_value = value
        service._robot_stop_lock = threading.Lock()
        service._robot_command_lock = threading.Lock()
        service._robot_stop = robot_stop
        service.amr = Mock()
        service.amr.outputs = MagicMock()
        service.amr.outputs.outputList = [f"o{number}" for number in range(1, 11)]
        return service

    def test_sets_same_named_robot_output_from_aas_boolean(self):
        service = self.make_service("true")

        service.update_digital_output("o3", "robot_output[2]")

        service._agv_client.get_value.assert_called_once_with("robot_output[2]")
        service.amr.outputs.__setitem__.assert_called_once_with("o3", True)

    def test_false_value_turns_output_off(self):
        service = self.make_service("false")

        service.update_digital_output("o4", "robot_output[3]")

        service.amr.outputs.__setitem__.assert_called_once_with("o4", False)

    def test_output_is_blocked_by_robot_stop(self):
        service = self.make_service("true", robot_stop=True)

        service.update_digital_output("o1", "robot_output[0]")

        service.amr.outputs.__setitem__.assert_not_called()

    def test_invalid_value_is_not_sent(self):
        service = self.make_service("on")

        service.update_digital_output("o1", "robot_output[0]")

        service.amr.outputs.__setitem__.assert_not_called()
        service._logger.error.assert_called_once()

    def test_missing_robot_output_logs_reported_output_list_without_traceback(self):
        service = self.make_service("true")
        service.amr.outputs.outputList = ["o6", "o8"]

        service.update_digital_output("o7", "robot_output[6]")

        service.amr.outputs.__setitem__.assert_not_called()
        service._logger.error.assert_called_once_with(
            "Robot does not expose digital output %s; "
            "robot reports outputs: %s",
            "o7",
            ["o6", "o8"],
        )

    def test_generated_operation_captures_its_output_id(self):
        service = AGVService.__new__(AGVService)
        service.update_digital_output = Mock()
        operation = service._make_digital_output_operation("o7", "robot_output[6]")

        operation("{}")

        service.update_digital_output.assert_called_once_with("o7", "robot_output[6]")
        self.assertEqual(operation.__name__, "update_digital_output_o7")

    def test_initialization_applies_each_aas_output_once(self):
        service = AGVService.__new__(AGVService)
        service._digital_output_paths = tuple(
            (f"o{number}", f"robot_output[{number - 1}]")
            for number in range(1, 11)
        )
        service.update_digital_output = Mock()

        service.initialize_digital_outputs()

        self.assertEqual(
            service.update_digital_output.call_args_list,
            [
                call(f"o{number}", f"robot_output[{number - 1}]")
                for number in range(1, 11)
            ],
        )


if __name__ == "__main__":
    unittest.main()
