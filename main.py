"""main.py - Entry point for the AGV AAS agent.

Configures and starts an AAS agent with one AGV service, using MQTT
or polling to monitor the storage and AGV submodels.

Stop: Ctrl+C or `systemctl stop <service>`
"""

import logging
import signal
import threading
import types
from typing import Final

from aas_agent import (
    AasAgent,
    AgentConfig,
    ListenerConfig,
    SubmodelWatch,
    AGVService,
    AGVServiceConfig,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s.%(msecs)03d [%(levelname)-8s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)

# =============================================================================
# Constants
# =============================================================================

MQTT_HOST: Final[str] = "localhost"
EVENT_MODE: Final = "mqtt"  # Change to "polling" to run without an MQTT broker.
POLL_INTERVAL_SECONDS: Final[float] = 1.0

LOCAL_AAS: Final[str] = "http://localhost:8082"
"""Base URL of the local AAS instance (edge device)."""

# =============================================================================
# Start
# =============================================================================


def main() -> None:
    """Start the AGV agent and wait for a stop signal."""
    stop_event = threading.Event()
    def handle_signal(
        sig: int,
        frame: types.FrameType | None,
    ) -> None:
        """Request a graceful shutdown."""
        logging.info("Signal received, shutting down...")
        stop_event.set()
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    agv_service_config = AGVServiceConfig()
    agv_service = AGVService(agv_service_config)
    services = [agv_service]
    agent_config = AgentConfig(
        listener=ListenerConfig(
            mode=EVENT_MODE,
            host=MQTT_HOST,
            client_id="aas-agent-agv",
            poll_interval_seconds=POLL_INTERVAL_SECONDS,
            watches=[
                SubmodelWatch(
                    base_url=LOCAL_AAS,
                    submodel_id=(
                       "https://example.com/ids/sm/1665_5463_6950_6520"
                    ),
                    services=[agv_service],
                    operation_topics=[
                        "Red_parts",
                        "min_number_red_parts",
                    ],
                ),
                SubmodelWatch(
                    base_url=LOCAL_AAS,
                    submodel_id=(
                        "https://example.com/ids/sm/6603_7532_6748_8337"
                    ),
                    services=[agv_service],
                    operation_topics=[
                        agv_service_config.min_battery_allowed_idshort,
                        agv_service_config.refresh_interval_idshort,
                        agv_service_config.robot_stop_idshort,
                        agv_service_config.do_task_idshort,
                        *[f"robot_output[{index}]" for index in range(10)],
                    ],
                ),
            ],
        ),
    )
    agent = AasAgent(agent_config, services)
    try:
        agent.start()
        print(f"Agent running in {EVENT_MODE} mode...")
        stop_event.wait()
    finally:
        agent.stop()

if __name__ == "__main__":
    main()
 