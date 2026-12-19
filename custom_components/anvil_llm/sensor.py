"""Sensors for Anvil-LLM."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_NEW_SERVER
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
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    AnvilSensorDescription(
        key="active_requests",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:tray-full",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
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
