"""emission_service_config.py - Configuration classes for the emission service."""

from dataclasses import dataclass, field


@dataclass
class SubmodelElementConfig:
    """Reference to a SubmodelElement in any AAS repository."""
    base_url: str
    submodel_id: str
    id_short: str


@dataclass
class AGVConfig:
    """Configuration for AGV battery monitoring."""
    Battery_interval_seconds: int = 30    # Fallback interval between battery readings


@dataclass
class AGVServiceConfig:
    """Configuration for the AGV service."""
    robot_enabled: bool = False
    robot_host: str = "192.168.10.28"
    robot_password: str = "zhaw"
    robot_port: int = 7171
    base_url: str = "http://localhost:8082"
    product_url: str = "http://localhost:8082"
    submodel_id: str = "https://example.com/ids/sm/1665_5463_6950_6520"
    agv_submodel_id: str = "https://example.com/ids/sm/6603_7532_6748_8337"
    sensor: SubmodelElementConfig = field(
        default_factory=lambda: SubmodelElementConfig(
            "http://localhost:8082",
            "http://example.com/submodel/monitoring",
            "sensorvalue0",
        )
    )
    station_index: int = 0

    # Production storage values
    value_idshort: str = "Red_parts"
    min_number_red_parts: str = "min_number_red_parts"
    min_battery_allowed_idshort: str = "Settings.min_battery_allowed"
    refresh_interval_idshort: str = "Settings.refresh_intervall"
    robot_stop_idshort: str = "Actions.robot_stop"
    do_task_idshort: str = "Actions.do_task"
    info_idshort: str = "Info.info"
    battery_charge_idshort: str = "Info.battery_charge"
    agv_status_idshort: str = "Info.agv_status"
    loc_score_idshort: str = "Info.loc_score"
    replenishment_goal: str = "ProductionStorage"

    # Aggregation settings
    AGV: AGVConfig = field(default_factory=lambda: AGVConfig())

    # Optional overrides for default paths
    Battery_trigger_path_override: str | None = None
    Battery_reset_path_override: str | None = None
    current_cf_submodel_override: str | None = None


    # Helper function for generating station paths
    def _station_path(self, suffix: str) -> str:
        """Generate the station path with the given suffix."""
        return f"Stations[{self.station_index}].{suffix}"

    # Set the default paths based on the station index if no overrides are provided.

    @property
    def Battery_trigger_path(self) -> str:
        """Get the battery trigger path, using override if available."""
        return self.Battery_trigger_path_override or self._station_path("triggeraggregation")

    @property
    def Battery_reset_path(self) -> str:
        """Get the battery reset path, using override if available."""
        return self.Battery_reset_path_override or self._station_path("resetaggregation")
