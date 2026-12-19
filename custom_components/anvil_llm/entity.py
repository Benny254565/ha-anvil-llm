"""Base entity for Anvil-LLM."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import AnvilCoordinator


class AnvilEntity(Entity):
    """Common behaviour for all Anvil-LLM entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: AnvilCoordinator,
        key: str,
        sid: str | None = None,
    ) -> None:
        """Initialise the entity."""
        super().__init__()
        self.coordinator = coordinator
        self.sid = sid
        entry = coordinator.entry
        suffix = f"{sid}_{key}" if sid else key
        self._attr_unique_id = f"{entry.entry_id}_{suffix}"
        self._attr_translation_key = key
        if sid:
            self._attr_translation_placeholders = {"server": coordinator.server_name(sid)}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title or "Anvil-LLM",
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    @property
    def available(self) -> bool:
        """Available while Anvil reports online."""
        return self.coordinator.available

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.sid:
            self._attr_translation_placeholders = {
                "server": self.coordinator.server_name(self.sid)
            }
        self.async_write_ha_state()
