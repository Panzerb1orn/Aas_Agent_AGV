"""Tests for copying robot digital inputs to the AGV submodel."""

import unittest
from unittest.mock import Mock, call

from aas_agent.services.AGV_service.AGV_service import AGVService


class RobotInputs(dict):
    def __init__(self, values):
        super().__init__(values)
        self.inputList = list(values)


class AGVDigitalInputTests(unittest.TestCase):
    def make_service(self, inputs):
        service = AGVService.__new__(AGVService)
        service._config = Mock(robot_enabled=True)
        service._logger = Mock()
        service._agv_client = Mock()
        service._agv_client.set_value.return_value = True
        service.amr = Mock()
        service.amr.inputs = inputs
        return service

    def test_all_matching_robot_inputs_are_uploaded_as_boolean_values(self):
        inputs = RobotInputs(
            {f"i{number}": number % 2 == 0 for number in range(1, 11)}
        )
        service = self.make_service(inputs)

        service.update_digital_inputs()

        self.assertEqual(
            service._agv_client.set_value.call_args_list,
            [
                call("robot_input[0]", "false"),
                call("robot_input[1]", "true"),
                call("robot_input[2]", "false"),
                call("robot_input[3]", "true"),
                call("robot_input[4]", "false"),
                call("robot_input[5]", "true"),
                call("robot_input[6]", "false"),
                call("robot_input[7]", "true"),
                call("robot_input[8]", "false"),
                call("robot_input[9]", "true"),
            ],
        )

    def test_missing_robot_inputs_are_logged_and_skipped(self):
        service = self.make_service(RobotInputs({"i1": True}))

        service.update_digital_inputs()

        service._agv_client.set_value.assert_called_once_with(
            "robot_input[0]", "true"
        )
        service._logger.warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
