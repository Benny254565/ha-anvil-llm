"""Buttons for Anvil-LLM servers."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CMD_RESTART, CMD_START, CMD_STOP, DOMAIN, SIGNAL_NEW_SERVER
from .coordinator import AnvilCoordinator
from .entity import AnvilEntity

BUTTONS: tuple[tuple[str, str, str], ...] = (
    (CMD_START, "start", "mdi:play"),
    (CMD_STOP, "stop", "mdi:stop"),
    (CMD_RESTART, "restart", "mdi:restart"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Anvil-LLM buttons."""
    coordinator: AnvilCoordinator = hass.data[DOMAIN][entry.entry_id]
    added: set[str] = set()

    @callback
    def _add_server(sid: str) -> None:
        if sid in added:
            return
        added.add(sid)
        async_add_entities(
            AnvilServerButton(coordinator, sid, cmd, key, icon)
            for cmd, key, icon in BUTTONS
        )

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, SIGNAL_NEW_SERVER.format(entry_id=entry.entry_id), _add_server
        )
    )
    for sid in coordinator.server_ids():
        _add_server(sid)


class AnvilServerButton(AnvilEntity, ButtonEntity):
    """Start, stop or restart one Anvil server."""

    def __init__(
        self, coordinator: AnvilCoordinator, sid: str, command: str, key: str, icon: str
    ) -> None:
        """Initialise."""
        super().__init__(coordinator, key, sid)
        self._command = command
        self._attr_icon = icon

    async def async_press(self) -> None:
        """Publish the command."""
        await self.coordinator.async_send_command(self.sid, self._command)
