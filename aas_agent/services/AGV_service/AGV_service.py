"""AGV_service-py - Reads AGV Battery Percentage, current supply in Production Storage and sends job to AGV if necessary."""

from collections import deque
from collections.abc import Callable
import json
import logging
import threading

from basyx.aas import model

from ...config.AGV_service_config import AGVServiceConfig
from ...core.base_operation_service import BaseOperationService, GuardResult
from ...core.utils.submodel_repository import SubmodelRepository
from ...PyARCL.PyARCL import Robot

logger = logging.getLogger(__name__)


class AASInfoLogHandler(logging.Handler):
    """Keep the latest 100 AGV log messages in the configured AAS property."""

    def __init__(self, client: SubmodelRepository, id_short: str) -> None:
        super().__init__(level=logging.INFO)
        self._client = client
        self._id_short = id_short
        self._lock = threading.Lock()
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
        existing_value = client.get_value(id_short)
        existing_entries = (
            existing_value.splitlines()
            if isinstance(existing_value, str) and existing_value
            else []
        )
        self._entries: deque[str] = deque(existing_entries[-100:], maxlen=100)

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith("AGV status uploaded:"):
            return

        formatted_message = self.format(record).replace("\r", " ").replace("\n", " | ")
        try:
            with self._lock:
                self._entries.append(formatted_message)
                history = "\n".join(self._entries)
                if not self._client.set_value(self._id_short, history):
                    logger.error(
                        "Failed to write AGV log history to AAS property %s",
                        self._id_short,
                    )
        except Exception:
            logger.exception(
                "Failed to write AGV log history to AAS property %s",
                self._id_short,
            )


class AGVService(BaseOperationService):
    """Service for Reading AGV Battery Percentage, current supply in Production Storage and sending job to AGV if necessary.

    Operations are explicitly registered in __init__ via self.register().
    Each operation is bound to a topic (idShort) and triggered by the EventHandler
    when a matching MQTT message is received.
    """

  #  def __init__(self, config: AGVServiceConfig) -> None:
    def __init__(self, config: AGVServiceConfig) -> None:
        """Initialize the AGVService with the given configuration.

        Args:
            config: Configuration for this AGV service instance,
                    including AAS URLs, submodel IDs, sensor path, and aggregation settings.
        """
        self._config = config
        self.amr: Robot | None = None
        if self._config.robot_enabled:
            self.amr = Robot(
                self._config.robot_host,
                password=self._config.robot_password,
                port=self._config.robot_port,
            )

        # ── Locks ─────────────────────────────────────────────────────────
        self._battery_level_lock = threading.Lock()
        self._battery_level: int | None = None
        self._robot_stop_lock = threading.Lock()
        self._robot_command_lock = threading.Lock()
        self._robot_stop: bool | None = None
        self._refresh_interval_lock = threading.Lock()
        self._refresh_interval_changed = threading.Event()

        # ── Clients ───────────────────────────────────────────────────────
        self._part_storage_client = SubmodelRepository(
            self._config.base_url,
            self._config.submodel_id,
        )
        self._agv_client = SubmodelRepository(
            self._config.base_url,
            self._config.agv_submodel_id,
        )
        self._info_idshort = self._config.info_idshort
        self._logger = logging.getLogger(f"{__name__}.AGVService.{id(self)}")
        self._info_log_handler = AASInfoLogHandler(
            self._agv_client,
            self._info_idshort,
        )
        self._logger.addHandler(self._info_log_handler)
        self._refresh_interval_idshort = self._config.refresh_interval_idshort
        self._refresh_interval_seconds = self._get_refresh_interval_seconds()
        self._value_idshort = self._config.value_idshort
        self._min_number_red_parts = self._config.min_number_red_parts
        self._min_battery_allowed_idshort = self._config.min_battery_allowed_idshort
        self._robot_stop_idshort = self._config.robot_stop_idshort
        self._do_task_idshort = self._config.do_task_idshort
        self._battery_charge_idshort = self._config.battery_charge_idshort
        self._agv_status_idshort = self._config.agv_status_idshort
        self._loc_score_idshort = self._config.loc_score_idshort
        self._digital_output_paths = tuple(
            (f"o{number}", f"robot_output[{number - 1}]")
            for number in range(1, 11)
        )
        self._replenishment_goal = self._config.replenishment_goal
        self._dispatch_sent = False
        self._charging_sent = False
        self._robot_status: str | None = None

        # ── BaseOperationService init (empty registry) ────────────────────
        super().__init__()

        # ── Register operations ───────────────────────────────────────────
        self.register(self.update_current_supply, topic=self._value_idshort)
        self.register(self.update_min_supply, topic=self._min_number_red_parts)
        self.register(
            self.update_min_battery_allowed,
            topic=self._min_battery_allowed_idshort,
        )
        self.register(
            self.update_refresh_interval,
            topic=self._refresh_interval_idshort,
        )
        self.register(self.update_robot_stop, topic=self._robot_stop_idshort)
        self.register(self.update_do_task, topic=self._do_task_idshort)
        for output_id, output_path in self._digital_output_paths:
            self.register(
                self._make_digital_output_operation(output_id, output_path),
                topic=output_path,
            )

        # ── Load initial values ────────────────────────────────────────────
        self.update_robot_stop()
        self.initialize_digital_outputs()
        self._current_supply = self.update_current_supply()
        self._min_supply = self.update_min_supply()
        self._min_battery_allowed = self.update_min_battery_allowed()
        if self._config.robot_enabled:
            self._battery_level = self.check_status()
        else:
            self._logger.info("Robot operation disabled")
        self.update_battery_charge()
        self.check_and_dispatch()
        self.check_and_charge()

        # ── Start Background Monitor ───────────────────────────────────────
        self._stop_monitor = threading.Event()
        self._monitor_thread: threading.Thread | None = None
        if self._config.robot_enabled:
            self._monitor_thread = threading.Thread(
                target=self._battery_monitor_loop,
                daemon=True,
            )
            self._monitor_thread.start()

    def _battery_monitor_loop(self) -> None:
        """Background loop to update battery level at the configured interval."""
        while not self._stop_monitor.is_set():
            with self._refresh_interval_lock:
                interval = self._refresh_interval_seconds
            interval_changed = self._refresh_interval_changed.wait(interval)
            self._refresh_interval_changed.clear()
            if self._stop_monitor.is_set():
                break
            if interval_changed:
                continue

            self._battery_level = self.check_status()
            self.update_battery_charge()
            self.check_and_dispatch()
            self.check_and_charge()
            self._logger.info(f"Scheduled Update: Battery level is {self._battery_level}%")

    def _get_refresh_interval_seconds(self) -> int:
        """Read the refresh interval from the AGV submodel or use its configured fallback."""
        fallback = self._config.AGV.Battery_interval_seconds
        if fallback <= 0:
            raise ValueError("AGV.Battery_interval_seconds must be positive")

        value = self._agv_client.get_value(self._refresh_interval_idshort)
        try:
            interval = int(value)
            if interval <= 0:
                raise ValueError("refresh interval must be positive")
        except (TypeError, ValueError):
            self._logger.warning(
                "Could not read a positive refresh_intervall from the AAS; "
                "using configured fallback of %s seconds",
                fallback,
            )
            return fallback
        self._logger.info(
            "Battery refresh interval loaded from AAS: %s seconds",
            interval,
        )
        return interval

    def update_refresh_interval(self, payload: str = "") -> int:
        """Read and apply an updated AAS battery refresh interval."""
        interval = self._get_refresh_interval_seconds()
        with self._refresh_interval_lock:
            changed = interval != self._refresh_interval_seconds
            self._refresh_interval_seconds = interval
        if changed:
            self._refresh_interval_changed.set()
            self._logger.info("Refresh interval updated from AAS: %s seconds", interval)
        return interval

    def stop(self) -> None:
        """Stop the background thread gracefully."""
        self._stop_monitor.set()
        self._refresh_interval_changed.set()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            self._monitor_thread.join()
        super().stop()

    def update_current_supply(self, payload: str = "") -> int | None:
        """Fetch the current supply from the AAS."""
        try:
            response = self._part_storage_client.get_value(self._value_idshort)
            self._logger.info(f"Current supply fetched: {response}")

            self._current_supply = int(response)
            self.check_and_dispatch()
            return self._current_supply
        except Exception as e:
            self._logger.error(f"Failed to fetch supply from AAS: {e}")
            return None
        
    def update_min_supply(self, payload: str = "") -> int | None:
        """Fetch the minimum supply from the AAS."""
        try:
            response = self._part_storage_client.get_value(self._min_number_red_parts)
            self._logger.info(f"Minimum supply fetched: {response}")

            self._min_supply = int(response)
            self.check_and_dispatch()
            return self._min_supply
        except Exception as e:
            self._logger.error(f"Failed to fetch minimum supply from AAS: {e}")
            return None

    def update_min_battery_allowed(self, payload: str = "") -> int | None:
        """Fetch the minimum battery level allowed for AGV operation."""
        try:
            response = self._agv_client.get_value(self._min_battery_allowed_idshort)
            if response is None:
                raise ValueError("AAS returned no value")

            self._min_battery_allowed = int(response)
            self._logger.info(
                f"Minimum allowed battery fetched: {self._min_battery_allowed}%"
            )
            self.check_and_dispatch()
            self.check_and_charge()
            return self._min_battery_allowed
        except (TypeError, ValueError) as e:
            self._logger.error(f"Failed to parse minimum allowed battery: {e}")
            return None

    def update_robot_stop(self, payload: str = "") -> bool | None:
        """Refresh the AAS motion-stop flag and apply its transition."""
        value = self._agv_client.get_value(self._robot_stop_idshort)
        if value is None:
            self._logger.error("Failed to read robot stop flag from AAS")
            stop_requested = None
        elif value.strip().lower() in {"true", "false"}:
            stop_requested = value.strip().lower() == "true"
        else:
            self._logger.error("Invalid robot stop flag from AAS: %r", value)
            stop_requested = None

        with self._robot_stop_lock:
            was_stopped = self._robot_stop
            self._robot_stop = stop_requested

        if stop_requested is True:
            with self._robot_command_lock:
                self._dispatch_sent = False
                self._charging_sent = False
                with self._robot_stop_lock:
                    stop_is_active = self._robot_stop is True
                if (
                    was_stopped is not True
                    and stop_is_active
                    and self._config.robot_enabled
                    and self.amr
                ):
                    try:
                        self.amr.stop()
                        self._logger.info("Robot stop command sent")
                    except Exception:
                        self._logger.exception("Failed to stop robot")

        if stop_requested is False:
            self.check_and_dispatch()
            self.check_and_charge()
        return stop_requested

    def _robot_motion_allowed(self) -> bool:
        """Allow motion only after the AAS explicitly clears robot_stop."""
        with self._robot_stop_lock:
            return self._robot_stop is False

    def update_do_task(self, payload: str = "") -> None:
        """Execute a robot command described by the AAS do_task property."""
        value = self._agv_client.get_value(self._do_task_idshort)
        if value is None:
            self._logger.error("Failed to read do_task command from AAS")
            return

        try:
            command = json.loads(value)
        except json.JSONDecodeError as e:
            self._logger.error("Invalid JSON in AAS do_task command: %s", e)
            return

        if not isinstance(command, dict):
            self._logger.error("AAS do_task command must be a JSON object")
            return

        action = command.get("command")
        if action == "doTask":
            task = command.get("task")
            attributes = command.get("attributes")
            if (
                not isinstance(task, str)
                or not task.strip()
                or not isinstance(attributes, str)
            ):
                self._logger.error(
                    "AAS do_task doTask command requires a non-empty task "
                    "and string attributes"
                )
                return
        elif action not in {"dock", "undock"}:
            self._logger.error("Unsupported AAS do_task command: %r", action)
            return

        if not self._config.robot_enabled or self.amr is None:
            self._logger.error("Cannot execute do_task command: robot operation disabled")
            return

        with self._robot_command_lock:
            if not self._robot_motion_allowed():
                self._logger.info("AAS do_task command blocked by robot_stop")
                return
            try:
                if action == "doTask":
                    self.amr.doTask(task, attributes)
                elif action == "dock":
                    self.amr.dock()
                else:
                    self.amr.undock()
                self._logger.info("Executed AAS do_task command: %s", action)
            except Exception:
                self._logger.exception("Failed to execute AAS do_task command: %s", action)

    def check_status(self) -> int | None:
        """Fetch the current battery level from the AGV."""
        if not self._config.robot_enabled or self.amr is None:
            self._logger.info("Robot operation disabled")
            with self._battery_level_lock:
                self._battery_level = None
            return None

        self.update_digital_inputs()
        try:
            status = self.amr.status
            self._logger.info(
                "Robot status: state=%s, charge=%s%%, location=%s, "
                "localization_score=%s, temperature=%s",
                status.aramStatus,
                status.stateOfCharge,
                status.location,
                status.loc_score,
                status.temperature,
            )
            self._robot_status = str(status.aramStatus).strip().lower()
            self.update_agv_status(status.aramStatus)
            self.update_loc_score(status.loc_score)
            battery_level = status.stateOfCharge
            self._logger.info(f"Battery level fetched: {battery_level}%")
            with self._battery_level_lock:
                self._battery_level = battery_level
            return battery_level
        except Exception as e:
            self._logger.error(f"Failed to fetch battery level: {e}")
            self.update_agv_status(None)
            self.update_loc_score(None)
            with self._battery_level_lock:
                self._battery_level = None
            return None

    def update_digital_inputs(self) -> None:
        """Copy robot inputs i1 through i10 to matching AAS properties."""
        if not self._config.robot_enabled or self.amr is None:
            return

        try:
            inputs = self.amr.inputs
        except Exception:
            self._logger.exception("Failed to read robot digital inputs")
            return

        input_names = set(inputs.inputList)
        expected_names = [f"i{number}" for number in range(1, 11)]
        missing_names = [name for name in expected_names if name not in input_names]
        if missing_names:
            self._logger.warning(
                "Robot is missing expected digital inputs; skipping them: %s",
                missing_names,
            )

        updated_values = []
        for index, name in enumerate(expected_names):
            if name not in input_names:
                continue
            try:
                value = "true" if inputs[name] else "false"
            except Exception:
                self._logger.exception("Failed to read robot digital input %s", name)
                continue

            aas_path = f"robot_input[{index}]"
            if self._agv_client.set_value(aas_path, value):
                updated_values.append(f"{name}={value}")
            else:
                self._logger.error(
                    "Failed to upload robot digital input %s at %s",
                    name,
                    aas_path,
                )

        if updated_values:
            self._logger.info("Robot digital inputs updated: %s", ", ".join(updated_values))

    def _make_digital_output_operation(
        self, output_id: str, output_path: str
    ) -> Callable[[str], None]:
        """Create an operation that applies one AAS digital output to the robot."""
        def update_output(payload: str = "") -> None:
            self.update_digital_output(output_id, output_path)

        update_output.__name__ = f"update_digital_output_{output_id}"
        return update_output

    def initialize_digital_outputs(self) -> None:
        """Apply the current AAS output values once during service startup."""
        for output_id, output_path in self._digital_output_paths:
            self.update_digital_output(output_id, output_path)

    def update_digital_output(
        self, output_id: str, output_path: str, payload: str = ""
    ) -> None:
        """Apply one Boolean AAS list value to the same-named robot output."""
        value = self._agv_client.get_value(output_path)
        if value is None:
            self._logger.error("Failed to read AAS digital output %s", output_id)
            return

        normalized_value = value.strip().lower()
        if normalized_value not in {"true", "false", "1", "0"}:
            self._logger.error(
                "Invalid Boolean value for AAS digital output %s: %r",
                output_id,
                value,
            )
            return
        output_state = normalized_value in {"true", "1"}

        if not self._config.robot_enabled or self.amr is None:
            self._logger.error(
                "Cannot set robot digital output %s: robot operation disabled",
                output_id,
            )
            return

        with self._robot_command_lock:
            if not self._robot_motion_allowed():
                self._logger.info(
                    "Robot digital output %s blocked by robot_stop",
                    output_id,
                )
                return
            try:
                outputs = self.amr.outputs
                available_outputs = outputs.outputList
                if output_id not in available_outputs:
                    self._logger.error(
                        "Robot does not expose digital output %s; "
                        "robot reports outputs: %s",
                        output_id,
                        available_outputs,
                    )
                    return

                outputs[output_id] = output_state
                self._logger.info(
                    "Robot digital output %s set to %s",
                    output_id,
                    normalized_value,
                )
            except Exception:
                self._logger.exception(
                    "Failed to set robot digital output %s",
                    output_id,
                )

    def update_battery_charge(self) -> None:
        """Upload the current battery level to the AGV submodel."""
        with self._battery_level_lock:
            battery_level = self._battery_level

        value = battery_level if battery_level is not None else 404
        if self._agv_client.set_value(self._battery_charge_idshort, value):
            self._logger.info(f"Battery charge uploaded: {value}%")
        else:
            self._logger.error(f"Failed to upload battery charge: {value}")

    def update_agv_status(self, status: str | None) -> None:
        """Upload the current robot status to the AGV submodel."""
        value = status if status is not None else "404"
        if self._agv_client.set_value(self._agv_status_idshort, value):
            self._logger.info(f"AGV status uploaded: {value}")
        else:
            self._logger.error(f"Failed to upload AGV status: {value}")

    def update_loc_score(self, score: float | None) -> None:
        """Upload the current robot localization score to the AGV submodel."""
        value = int(round(score)) if score is not None else 404
        if self._agv_client.set_value(self._loc_score_idshort, value):
            self._logger.info(f"Localization score uploaded: {value}")
        else:
            self._logger.error(f"Failed to upload localization score: {value}")

    def check_and_dispatch(self) -> None:
        """Send the AGV for replenishment when supply and battery levels allow it."""
        current_supply = getattr(self, "_current_supply", None)
        min_supply = getattr(self, "_min_supply", None)
        min_battery = getattr(self, "_min_battery_allowed", None)

        if current_supply is None or min_supply is None or min_battery is None:
            return

        with self._battery_level_lock:
            battery_level = self._battery_level

        if current_supply >= min_supply:
            self._dispatch_sent = False
            return

        if self._dispatch_sent:
            return

        if battery_level is None or not self._config.robot_enabled or self.amr is None:
            self._logger.error(
                "Cannot dispatch AGV: battery level is not available."
            )
            return

        if battery_level <= min_battery:
            self._logger.error(
                f"Cannot dispatch AGV: battery level is too low "
                f"({battery_level}% <= minimum {min_battery}%)."
            )
            return

        with self._robot_command_lock:
            if not self._robot_motion_allowed():
                self._logger.info("AGV dispatch blocked by robot_stop")
                return
            if self._dispatch_sent:
                return
            try:
                self.amr.queuePickup(self._replenishment_goal)
                self._dispatch_sent = True
                self._logger.info(
                    f"AGV dispatched to {self._replenishment_goal}: "
                    f"supply={current_supply}, minimum={min_supply}, "
                    f"battery={battery_level}%"
                )
            except Exception as e:
                self._logger.error(
                    f"Failed to dispatch AGV to {self._replenishment_goal}: {e}"
                )

    def check_and_charge(self) -> None:
        """Dock the AGV when its battery is low and it has no active job."""
        if not self._config.robot_enabled or self.amr is None:
            return
        if not self._robot_motion_allowed():
            return

        with self._battery_level_lock:
            battery_level = self._battery_level
        min_battery = getattr(self, "_min_battery_allowed", None)

        battery_is_low = (
            battery_level is not None
            and min_battery is not None
            and battery_level <= min_battery
        )

        if self._robot_status != "idle" and not battery_is_low:
            self._charging_sent = False
            return

        if self._charging_sent:
            return

        try:
            current_job_id = self.amr.info["Queue Job ID"]
        except Exception as e:
            self._logger.error(f"Cannot determine whether AGV has an active job: {e}")
            return

        if current_job_id:
            try:
                current_job = self.amr.queue[current_job_id]
                if not current_job.iscomplete:
                    self._logger.info(
                        f"AGV charging deferred while job '{current_job_id}' is active."
                    )
                    return
            except Exception as e:
                self._logger.error(
                    f"Cannot determine completion of AGV job '{current_job_id}': {e}"
                )
                return

        with self._robot_command_lock:
            if not self._robot_motion_allowed():
                self._logger.info("AGV charging blocked by robot_stop")
                return
            if self._charging_sent:
                return
            try:
                self.amr.dock()
                self._charging_sent = True
                self._logger.info(
                    f"AGV sent to charge: battery={battery_level}%, "
                    f"minimum={min_battery}%"
                )
            except Exception as e:
                self._logger.error(f"Failed to send AGV to charge: {e}")
