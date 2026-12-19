"""Model selector for Anvil-LLM servers."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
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
    """Set up Anvil-LLM model selects."""
    coordinator: AnvilCoordinator = hass.data[DOMAIN][entry.entry_id]
    added: set[str] = set()

    @callback
    def _add_server(sid: str) -> None:
        if sid in added:
            return
        added.add(sid)
        async_add_entities([AnvilModelSelect(coordinator, sid)])

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_NEW_SERVER.format(entry_id=entry.entry_id), _add_server
        )
    )
    for sid in coordinator.server_ids():
        _add_server(sid)


class AnvilModelSelect(AnvilEntity, SelectEntity):
    """Select the model loaded by one Anvil server (Pro action in Anvil)."""

    _attr_icon = "mdi:cube-outline"

    def __init__(self, coordinator: AnvilCoordinator, sid: str) -> None:
        """Initialise."""
        super().__init__(coordinator, "model", sid)

    @property
    def options(self) -> list[str]:
        """Available models."""
        return self.coordinator.options_for(self.sid)

    @property
    def current_option(self) -> str | None:
        """Currently loaded model."""
        return self.coordinator.current_model(self.sid)

    async def async_select_option(self, option: str) -> None:
        """Publish the requested model."""
        await self.coordinator.async_set_model(self.sid, option)
