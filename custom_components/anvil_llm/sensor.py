"""Sensors for Anvil-LLM."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfInformation,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_NEW_GPU, SIGNAL_NEW_SERVER
from .coordinator import AnvilCoordinator
from .entity import AnvilEntity

UNIT_TOKENS_PER_SECOND = "tok/s"


def _number(value: Any) -> float | int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    number = _number(value)
    if number is None:
        return None
    try:
        return int(number)
    except (TypeError, ValueError, OverflowError):
        return None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


@dataclass(frozen=True, kw_only=True)
class AnvilSensorDescription(SensorEntityDescription):
    """Describe an Anvil-LLM host sensor."""

    value_fn: Callable[[Any], Any] = _number


HOST_SENSORS: tuple[AnvilSensorDescription, ...] = (
    AnvilSensorDescription(
        key="cpu",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:cpu-64-bit",
    ),
    AnvilSensorDescription(
        key="ram",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:memory",
    ),
    AnvilSensorDescription(
        key="gpu",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:expansion-card",
    ),
    AnvilSensorDescription(
        key="vram",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:memory",
    ),
    AnvilSensorDescription(
        key="tg_tps",
        native_unit_of_measurement=UNIT_TOKENS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:speedometer",
        suggested_display_precision=1,
    ),
    AnvilSensorDescription(
        key="pp_tps",
        native_unit_of_measurement=UNIT_TOKENS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:speedometer-medium",
        suggested_display_precision=1,
    ),
    AnvilSensorDescription(
        key="active_requests",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:tray-full",
    ),
    AnvilSensorDescription(
        key="active_model",
        icon="mdi:cube-outline",
        value_fn=_text,
    ),
    AnvilSensorDescription(
        key="server_status",
        icon="mdi:server",
        device_class=None,
        value_fn=_text,
    ),
    AnvilSensorDescription(
        key="avg_tg_tps",
        native_unit_of_measurement=UNIT_TOKENS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:speedometer",
        suggested_display_precision=1,
    ),
    AnvilSensorDescription(
        key="avg_pp_tps",
        native_unit_of_measurement=UNIT_TOKENS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:speedometer-medium",
        suggested_display_precision=1,
    ),
    AnvilSensorDescription(
        key="gpu_count",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:expansion-card-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_int,
    ),
)


@dataclass(frozen=True, kw_only=True)
class AnvilGpuSensorDescription(SensorEntityDescription):
    """Describe a per-GPU sensor.

    ``key`` is the metric used in unique ids and translation keys; ``value_key``
    is the JSON key in '{base}/gpu/{index}/state'.
    """

    value_key: str
    attr_keys: tuple[str, ...] = ()
    value_fn: Callable[[Any], Any] = _number


GPU_SENSORS: tuple[AnvilGpuSensorDescription, ...] = (
    AnvilGpuSensorDescription(
        key="gpu_utilization",
        value_key="utilization",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:expansion-card",
    ),
    AnvilGpuSensorDescription(
        key="gpu_vram",
        value_key="vram_percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:memory",
        attr_keys=("vram_used_mb", "vram_total_mb"),
    ),
    AnvilGpuSensorDescription(
        key="gpu_temperature",
        value_key="temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AnvilGpuSensorDescription(
        key="gpu_power",
        value_key="power_w",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        attr_keys=("power_limit_w",),
    ),
    AnvilGpuSensorDescription(
        key="gpu_vram_used",
        value_key="vram_used_mb",
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        attr_keys=("vram_total_mb",),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Anvil-LLM sensors."""
    coordinator: AnvilCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(AnvilHostSensor(coordinator, d) for d in HOST_SENSORS)

    added: set[str] = set()

    @callback
    def _add_server(sid: str) -> None:
        if sid in added:
            return
        added.add(sid)
        async_add_entities([AnvilServerStatusSensor(coordinator, sid)])

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_NEW_SERVER.format(entry_id=entry.entry_id), _add_server
        )
    )
    for sid in coordinator.server_ids():
        _add_server(sid)

    added_gpus: set[str] = set()

    @callback
    def _add_gpu(idx: str) -> None:
        if idx in added_gpus:
            return
        added_gpus.add(idx)
        async_add_entities(AnvilGpuSensor(coordinator, idx, d) for d in GPU_SENSORS)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_NEW_GPU.format(entry_id=entry.entry_id), _add_gpu
        )
    )
    for idx in coordinator.gpu_ids():
        _add_gpu(idx)





class AnvilHostSensor(AnvilEntity, SensorEntity):
    """A host-level sensor from '{base}/state'."""

    entity_description: AnvilSensorDescription

    def __init__(
        self, coordinator: AnvilCoordinator, description: AnvilSensorDescription
    ) -> None:
        """Initialise."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        return self.entity_description.value_fn(
            self.coordinator.host_state.get(self.entity_description.key)
        )


class AnvilServerStatusSensor(AnvilEntity, SensorEntity):
    """Status of one Anvil llama server."""

    _attr_icon = "mdi:server-network"

    def __init__(self, coordinator: AnvilCoordinator, sid: str) -> None:
        """Initialise."""
        super().__init__(coordinator, "server_status_server", sid)

    @property
    def native_value(self) -> str | None:
        """Return server status."""
        return self.coordinator.server_status(self.sid)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose name, model, port and server id."""
        state = self.coordinator.servers.get(self.sid, {})
        return {
            "server_id": self.sid,
            "name": state.get("name"),
            "model": self.coordinator.current_model(self.sid),
            "port": state.get("port"),
        }


class AnvilGpuSensor(AnvilEntity, SensorEntity):
    """A per-GPU sensor from '{base}/gpu/{index}/state'."""

    entity_description: AnvilGpuSensorDescription

    def __init__(
        self,
        coordinator: AnvilCoordinator,
        idx: str,
        description: AnvilGpuSensorDescription,
    ) -> None:
        """Initialise."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self.gpu_index = idx
        # Keyed by index + metric only, so renaming the card keeps the unique id.
        self._attr_unique_id = (
            f"{coordinator.entry.entry_id}_gpu_{idx}_"
            f"{description.key.removeprefix('gpu_')}"
        )
        self._attr_translation_placeholders = {"gpu": idx}

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        return self.entity_description.value_fn(
            self.coordinator.gpu_state(self.gpu_index).get(
                self.entity_description.value_key
            )
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose GPU index, name and metric context."""
        state = self.coordinator.gpu_state(self.gpu_index)
        index = state.get("index")
        attrs: dict[str, Any] = {
            "gpu_index": (
                index
                if isinstance(index, int) and not isinstance(index, bool)
                else self.gpu_index
            ),
            "gpu_name": self.coordinator.gpu_name(self.gpu_index),
        }
        for key in self.entity_description.attr_keys:
            attrs[key] = state.get(key)
        return attrs
