"""Constants for the Anvil-LLM integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "anvil_llm"

CONF_BASE_TOPIC: Final = "base_topic"
CONF_NODE_ID: Final = "node_id"
CONF_DISCOVERY_PREFIX: Final = "discovery_prefix"
CONF_FALLBACK_MODELS: Final = "fallback_models"

DEFAULT_NAME: Final = "Anvil-LLM"
DEFAULT_BASE_TOPIC: Final = "anvil_llm"
DEFAULT_NODE_ID: Final = "anvil_llm"
DEFAULT_DISCOVERY_PREFIX: Final = "homeassistant"

MANUFACTURER: Final = "Anvil-LLM"
MODEL: Final = "Anvil-LLM Local LLM Server"

CMD_START: Final = "start"
CMD_STOP: Final = "stop"
CMD_RESTART: Final = "restart"
COMMANDS: Final = (CMD_START, CMD_STOP, CMD_RESTART)

PAYLOAD_ONLINE: Final = "online"
PAYLOAD_OFFLINE: Final = "offline"

# Placeholder Anvil publishes when its library is empty.
NO_MODELS_PLACEHOLDER: Final = "(no models)"

SIGNAL_NEW_SERVER: Final = f"{DOMAIN}_new_server_{{entry_id}}"
SIGNAL_NEW_GPU: Final = f"{DOMAIN}_new_gpu_{{entry_id}}"

SERVICE_START_SERVER: Final = "start_server"
SERVICE_STOP_SERVER: Final = "stop_server"
SERVICE_RESTART_SERVER: Final = "restart_server"
SERVICE_SWITCH_MODEL: Final = "switch_model"

ATTR_SERVER_ID: Final = "server_id"
ATTR_MODEL: Final = "model"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
