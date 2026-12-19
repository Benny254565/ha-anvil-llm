"""The Anvil-LLM integration."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_MODEL,
    ATTR_SERVER_ID,
    CMD_RESTART,
    CMD_START,
    CMD_STOP,
    DOMAIN,
    SERVICE_RESTART_SERVER,
    SERVICE_START_SERVER,
    SERVICE_STOP_SERVER,
    SERVICE_SWITCH_MODEL,
)
from .coordinator import AnvilCoordinator, topic_id

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SENSOR,
]

_SERVER_SCHEMA = {
    vol.Required(ATTR_SERVER_ID): cv.string,
    vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
}
COMMAND_SCHEMA = vol.Schema(_SERVER_SCHEMA)
SWITCH_MODEL_SCHEMA = vol.Schema({**_SERVER_SCHEMA, vol.Required(ATTR_MODEL): cv.string})


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Anvil-LLM from a config entry."""
    coordinator = AnvilCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await coordinator.async_start()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _async_register_services(hass)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator: AnvilCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        coordinator.async_stop()
        if not hass.data[DOMAIN]:
            for service in (
                SERVICE_START_SERVER,
                SERVICE_STOP_SERVER,
                SERVICE_RESTART_SERVER,
                SERVICE_SWITCH_MODEL,
            ):
                hass.services.async_remove(DOMAIN, service)
    return unloaded


def _resolve(hass: HomeAssistant, call: ServiceCall) -> tuple[AnvilCoordinator, str]:
    entries: dict[str, AnvilCoordinator] = hass.data.get(DOMAIN, {})
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id:
        coordinator = entries.get(entry_id)
        if coordinator is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_entry",
                translation_placeholders={"entry_id": entry_id},
            )
    elif len(entries) == 1:
        coordinator = next(iter(entries.values()))
    elif not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_entries"
        )
    else:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="multiple_entries"
        )
    raw = str(call.data[ATTR_SERVER_ID]).strip()
    sid = topic_id(raw)
    known = coordinator.server_ids()
    if raw not in known:
        # Allow using the friendly server name.
        matches = [s for s in known if coordinator.server_name(s).lower() == raw.lower()]
        if matches:
            sid = matches[0]
        elif sid not in known and known:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_server",
                translation_placeholders={"server_id": raw, "known": ", ".join(known)},
            )
    return coordinator, sid


def _async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_START_SERVER):
        return

    def _command_handler(command: str):
        async def _handle(call: ServiceCall) -> None:
            coordinator, sid = _resolve(hass, call)
            await coordinator.async_send_command(sid, command)

        return _handle

    async def _switch_model(call: ServiceCall) -> None:
        coordinator, sid = _resolve(hass, call)
        model = str(call.data[ATTR_MODEL]).strip()
        if not model:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="empty_model"
            )
        await coordinator.async_set_model(sid, model)

    hass.services.async_register(
        DOMAIN, SERVICE_START_SERVER, _command_handler(CMD_START), schema=COMMAND_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_STOP_SERVER, _command_handler(CMD_STOP), schema=COMMAND_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESTART_SERVER,
        _command_handler(CMD_RESTART),
        schema=COMMAND_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SWITCH_MODEL, _switch_model, schema=SWITCH_MODEL_SCHEMA
    )
