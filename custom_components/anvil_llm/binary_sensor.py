"""Binary sensors for Anvil-LLM."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_NEW_SERVER
from .coordinator import AnvilCoordinator
from .entity import AnvilEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Anvil-LLM binary sensors."""
    coordinator: AnvilCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([AnvilConnectivitySensor(coordinator)])

    added: set[str] = set()

    @callback
    def _add_server(sid: str) -> None:
        if sid in added:
            return
        added.add(sid)
        async_add_entities([AnvilServerRunningSensor(coordinator, sid)])

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_NEW_SERVER.format(entry_id=entry.entry_id), _add_server
        )
    )
    for sid in coordinator.server_ids():
        _add_server(sid)


class AnvilConnectivitySensor(AnvilEntity, BinarySensorEntity):
    """Host connectivity from the availability / LWT topic."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: AnvilCoordinator) -> None:
        """Initialise."""
        super().__init__(coordinator, "connectivity")

    @property
    def available(self) -> bool:
        """Always available so it can report 'offline'."""
        return True

    @property
    def is_on(self) -> bool | None:
        """Return True when Anvil is online."""
        return self.coordinator.online


class AnvilServerRunningSensor(AnvilEntity, BinarySensorEntity):
    """Whether one Anvil server is running."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: AnvilCoordinator, sid: str) -> None:
        """Initialise."""
        super().__init__(coordinator, "running", sid)

    @property
    def is_on(self) -> bool | None:
        """Return True when the server status is running."""
        status = self.coordinator.server_status(self.sid)
        if status is None:
            return None
        return status == "running"
