"""Config flow for Anvil-LLM."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_BASE_TOPIC,
    CONF_DISCOVERY_PREFIX,
    CONF_FALLBACK_MODELS,
    CONF_NODE_ID,
    DEFAULT_BASE_TOPIC,
    DEFAULT_DISCOVERY_PREFIX,
    DEFAULT_NAME,
    DEFAULT_NODE_ID,
    DOMAIN,
)

TEXT = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT))


def normalize_topic(value: Any) -> str:
    """Trim whitespace and slashes from a topic or prefix."""
    return str(value or "").strip().strip("/").strip()


def valid_topic(value: str) -> bool:
    """Return True if value is a usable topic prefix (no wildcards)."""
    if not value or "+" in value or "#" in value or "\x00" in value:
        return False
    return all(part != "" for part in value.split("/"))


def _user_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    d = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=d.get(CONF_NAME, DEFAULT_NAME)): TEXT,
            vol.Required(
                CONF_BASE_TOPIC, default=d.get(CONF_BASE_TOPIC, DEFAULT_BASE_TOPIC)
            ): TEXT,
            vol.Required(
                CONF_NODE_ID, default=d.get(CONF_NODE_ID, DEFAULT_NODE_ID)
            ): TEXT,
            vol.Required(
                CONF_DISCOVERY_PREFIX,
                default=d.get(CONF_DISCOVERY_PREFIX, DEFAULT_DISCOVERY_PREFIX),
            ): TEXT,
        }
    )


class AnvilLLMConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if "mqtt" not in self.hass.config.components:
            return self.async_abort(reason="mqtt_not_loaded")

        if user_input is not None:
            name = str(user_input.get(CONF_NAME) or DEFAULT_NAME).strip() or DEFAULT_NAME
            base_topic = normalize_topic(user_input.get(CONF_BASE_TOPIC))
            node_id = str(user_input.get(CONF_NODE_ID) or "").strip()
            discovery_prefix = normalize_topic(user_input.get(CONF_DISCOVERY_PREFIX))

            if not valid_topic(base_topic):
                errors[CONF_BASE_TOPIC] = "invalid_topic"
            if not node_id or any(c in node_id for c in "+#/"):
                errors[CONF_NODE_ID] = "invalid_node_id"
            if not valid_topic(discovery_prefix):
                errors[CONF_DISCOVERY_PREFIX] = "invalid_topic"

            if not errors:
                for entry in self._async_current_entries():
                    if normalize_topic(entry.data.get(CONF_BASE_TOPIC)) == base_topic:
                        return self.async_abort(reason="already_configured")
                await self.async_set_unique_id(base_topic)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_BASE_TOPIC: base_topic,
                        CONF_NODE_ID: node_id,
                        CONF_DISCOVERY_PREFIX: discovery_prefix,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return AnvilLLMOptionsFlow()


class AnvilLLMOptionsFlow(OptionsFlow):
    """Options: discovery prefix and fallback model list."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage options."""
        errors: dict[str, str] = {}
        current_prefix = self.config_entry.options.get(
            CONF_DISCOVERY_PREFIX,
            self.config_entry.data.get(CONF_DISCOVERY_PREFIX, DEFAULT_DISCOVERY_PREFIX),
        )
        current_models = self.config_entry.options.get(CONF_FALLBACK_MODELS, "")

        if user_input is not None:
            prefix = normalize_topic(user_input.get(CONF_DISCOVERY_PREFIX))
            if not valid_topic(prefix):
                errors[CONF_DISCOVERY_PREFIX] = "invalid_topic"
            else:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_DISCOVERY_PREFIX: prefix,
                        CONF_FALLBACK_MODELS: str(
                            user_input.get(CONF_FALLBACK_MODELS, "") or ""
                        ).strip(),
                    },
                )
            current_prefix = user_input.get(CONF_DISCOVERY_PREFIX, current_prefix)
            current_models = user_input.get(CONF_FALLBACK_MODELS, current_models)

        schema = vol.Schema(
            {
                vol.Required(CONF_DISCOVERY_PREFIX, default=current_prefix): TEXT,
                vol.Optional(CONF_FALLBACK_MODELS, default=current_models): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.TEXT, multiline=True
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
