"""MQTT state manager for Anvil-LLM."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from typing import Any

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    CONF_BASE_TOPIC,
    CONF_DISCOVERY_PREFIX,
    CONF_FALLBACK_MODELS,
    CONF_NODE_ID,
    DEFAULT_BASE_TOPIC,
    DEFAULT_DISCOVERY_PREFIX,
    DEFAULT_NODE_ID,
    NO_MODELS_PLACEHOLDER,
    PAYLOAD_ONLINE,
    SIGNAL_NEW_GPU,
    SIGNAL_NEW_SERVER,
)

_LOGGER = logging.getLogger(__name__)

_TOPIC_ID_RE = re.compile(r"[^a-zA-Z0-9_-]")


def topic_id(value: str) -> str:
    """Sanitise an id the same way Anvil's MQTT plugin does."""
    cleaned = _TOPIC_ID_RE.sub("", str(value))[:64]
    return cleaned or DEFAULT_NODE_ID


def decode_payload(payload: Any) -> str:
    """Return an MQTT payload as text."""
    if isinstance(payload, (bytes, bytearray)):
        return bytes(payload).decode("utf-8", errors="replace")
    return "" if payload is None else str(payload)


def parse_json_object(payload: Any) -> dict[str, Any] | None:
    """Parse a JSON object payload; return None for anything invalid."""
    text = decode_payload(payload).strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def parse_availability(payload: Any) -> bool:
    """Return True when the availability payload means online."""
    return decode_payload(payload).strip().lower() == PAYLOAD_ONLINE


def parse_model_list(value: Any) -> list[str]:
    """Parse a comma/newline separated model list (or a list) into names."""
    if value is None:
        return []
    items = [str(v) for v in value] if isinstance(value, list) else re.split(r"[\n,]", str(value))
    out: list[str] = []
    for item in items:
        item = item.strip()
        if item and item not in out:
            out.append(item)
    return out


def split_server_topic(topic: str, base_topic: str) -> tuple[str, str] | None:
    """Return (sid, leaf) for '{base}/server/{sid}/{leaf}' topics."""
    prefix = f"{base_topic}/server/"
    if not topic.startswith(prefix):
        return None
    rest = topic[len(prefix):].split("/")
    if len(rest) == 2 and rest[0]:
        return rest[0], rest[1]
    return None


def split_gpu_topic(topic: str, base_topic: str) -> tuple[str, str] | None:
    """Return (gpu_index, leaf) for '{base}/gpu/{index}/{leaf}' topics."""
    prefix = f"{base_topic}/gpu/"
    if not topic.startswith(prefix):
        return None
    rest = topic[len(prefix):].split("/")
    if len(rest) == 2 and rest[0].strip() and rest[1]:
        return rest[0], rest[1]
    return None


class AnvilCoordinator:
    """Subscribe to Anvil-LLM MQTT topics and keep the latest state."""

    def __init__(self, hass: HomeAssistant, entry: Any) -> None:
        """Initialise from a config entry."""
        self.hass = hass
        self.entry = entry
        data = {**entry.data, **entry.options}
        self.base_topic: str = str(data.get(CONF_BASE_TOPIC, DEFAULT_BASE_TOPIC)).strip("/")
        self.node_id: str = str(data.get(CONF_NODE_ID, DEFAULT_NODE_ID))
        self.device_id: str = topic_id(self.node_id)
        self.discovery_prefix: str = str(
            data.get(CONF_DISCOVERY_PREFIX, DEFAULT_DISCOVERY_PREFIX)
        ).strip("/")
        self.fallback_models: list[str] = parse_model_list(
            entry.options.get(CONF_FALLBACK_MODELS, "")
        )

        self.online: bool | None = None
        self.host_state: dict[str, Any] = {}
        self.servers: dict[str, dict[str, Any]] = {}
        self.server_models: dict[str, str] = {}
        self.model_options: dict[str, list[str]] = {}
        self._known_servers: set[str] = set()
        self.gpus: dict[str, dict[str, Any]] = {}
        self._known_gpus: set[str] = set()
        self._unsubs: list[Callable[[], None]] = []
        self._listeners: set[Callable[[], None]] = set()

    # ------------------------------------------------------------------ setup
    @property
    def availability_topic(self) -> str:
        """Topic carrying online/offline."""
        return f"{self.base_topic}/availability"

    @property
    def state_topic(self) -> str:
        """Host state topic."""
        return f"{self.base_topic}/state"

    def server_command_topic(self, sid: str) -> str:
        """Command topic for a server."""
        return f"{self.base_topic}/server/{sid}/command"

    def server_model_set_topic(self, sid: str) -> str:
        """Model set topic for a server."""
        return f"{self.base_topic}/server/{sid}/model/set"

    async def async_start(self) -> None:
        """Subscribe to all topics."""
        subs = [
            (self.availability_topic, self._handle_availability),
            (self.state_topic, self._handle_host_state),
            (f"{self.base_topic}/server/+/state", self._handle_server_state),
            (f"{self.base_topic}/server/+/model", self._handle_server_model),
            (f"{self.base_topic}/gpu/+/state", self._handle_gpu_state),
            (
                f"{self.discovery_prefix}/select/{self.device_id}/+/config",
                self._handle_discovery_config,
            ),
        ]
        for topic, handler in subs:
            self._unsubs.append(await mqtt.async_subscribe(self.hass, topic, handler))

    @callback
    def async_stop(self) -> None:
        """Unsubscribe from all topics."""
        while self._unsubs:
            self._unsubs.pop()()
        self._listeners.clear()

    # -------------------------------------------------------------- listeners
    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Register an entity update listener."""
        self._listeners.add(listener)

        @callback
        def _remove() -> None:
            self._listeners.discard(listener)

        return _remove

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _note_server(self, sid: str) -> None:
        if sid not in self._known_servers:
            self._known_servers.add(sid)
            async_dispatcher_send(
                self.hass, SIGNAL_NEW_SERVER.format(entry_id=self.entry.entry_id), sid
            )

    # --------------------------------------------------------------- handlers
    @callback
    def _handle_availability(self, msg: Any) -> None:
        self.online = parse_availability(msg.payload)
        self._notify()

    @callback
    def _handle_host_state(self, msg: Any) -> None:
        data = parse_json_object(msg.payload)
        if data is None:
            _LOGGER.warning("Ignoring invalid JSON on %s", msg.topic)
            return
        self.host_state = data
        self._notify()

    @callback
    def _handle_server_state(self, msg: Any) -> None:
        parsed = split_server_topic(msg.topic, self.base_topic)
        if parsed is None or parsed[1] != "state":
            return
        sid = parsed[0]
        if not decode_payload(msg.payload).strip():
            # Retained state cleared: server removed.
            self.servers.pop(sid, None)
            self._notify()
            return
        data = parse_json_object(msg.payload)
        if data is None:
            _LOGGER.warning("Ignoring invalid JSON on %s", msg.topic)
            return
        self.servers[sid] = data
        self._note_server(sid)
        self._notify()

    @callback
    def _handle_server_model(self, msg: Any) -> None:
        parsed = split_server_topic(msg.topic, self.base_topic)
        if parsed is None or parsed[1] != "model":
            return
        sid = parsed[0]
        self.server_models[sid] = decode_payload(msg.payload).strip()
        self._note_server(sid)
        self._notify()

    @callback
    def _note_gpu(self, idx: str) -> None:
        if idx not in self._known_gpus:
            self._known_gpus.add(idx)
            async_dispatcher_send(
                self.hass, SIGNAL_NEW_GPU.format(entry_id=self.entry.entry_id), idx
            )

    @callback
    def _handle_gpu_state(self, msg: Any) -> None:
        parsed = split_gpu_topic(msg.topic, self.base_topic)
        if parsed is None or parsed[1] != "state":
            return
        idx = parsed[0]
        if not decode_payload(msg.payload).strip():
            # Retained state cleared: keep the GPU known, drop stale values.
            if idx in self.gpus:
                self.gpus[idx] = {}
                self._notify()
            return
        data = parse_json_object(msg.payload)
        if data is None:
            _LOGGER.warning("Ignoring invalid JSON on %s", msg.topic)
            return
        self.gpus[idx] = data
        self._note_gpu(idx)
        self._notify()

    @callback
    def _handle_discovery_config(self, msg: Any) -> None:
        prefix = f"{self.discovery_prefix}/select/{self.device_id}/"
        topic = msg.topic
        if not topic.startswith(prefix) or not topic.endswith("/config"):
            return
        object_id = topic[len(prefix) : -len("/config")]
        if "/" in object_id or not object_id.endswith("_model"):
            return
        sid = object_id[: -len("_model")]
        if not sid:
            return
        if not decode_payload(msg.payload).strip():
            self.model_options.pop(sid, None)
            self._notify()
            return
        data = parse_json_object(msg.payload)
        options = data.get("options") if data else None
        if not isinstance(options, list):
            _LOGGER.debug("Ignoring invalid discovery config on %s", topic)
            return
        self.model_options[sid] = [
            str(o) for o in options if isinstance(o, (str, int, float)) and not isinstance(o, bool)
        ]
        self._note_server(sid)
        self._notify()

    # ------------------------------------------------------------------ state
    @property
    def available(self) -> bool:
        """Entities are available only while Anvil reports online."""
        return self.online is True

    def gpu_ids(self) -> list[str]:
        """Known GPU indexes, numeric ones in numeric order."""
        return sorted(
            self._known_gpus, key=lambda i: (0, int(i), "") if i.isdigit() else (1, 0, i)
        )

    def gpu_state(self, idx: str) -> dict[str, Any]:
        """Latest state for one GPU."""
        return self.gpus.get(idx, {})

    def gpu_name(self, idx: str) -> str | None:
        """GPU model name, if reported."""
        name = self.gpu_state(idx).get("name")
        return str(name) if name not in (None, "") else None

    def server_ids(self) -> list[str]:
        """Known server ids."""
        return sorted(self._known_servers)

    def server_name(self, sid: str) -> str:
        """Friendly server name."""
        name = self.servers.get(sid, {}).get("name")
        return str(name) if name else sid

    def server_status(self, sid: str) -> str | None:
        """Server status string."""
        status = self.servers.get(sid, {}).get("status")
        return str(status) if status is not None else None

    def current_model(self, sid: str) -> str | None:
        """Current model for a server."""
        model = self.server_models.get(sid)
        if model is None:
            model = self.servers.get(sid, {}).get("model")
        if model in (None, ""):
            return None
        return str(model)

    def options_for(self, sid: str) -> list[str]:
        """Merge discovered options, fallback models and the current model."""
        merged: list[str] = []
        current = self.current_model(sid)
        sources = [self.model_options.get(sid, []), self.fallback_models]
        if current:
            sources.append([current])
        for source in sources:
            for item in source:
                if item and item not in merged:
                    merged.append(item)
        real = [m for m in merged if m != NO_MODELS_PLACEHOLDER]
        return real or merged or [NO_MODELS_PLACEHOLDER]

    # --------------------------------------------------------------- commands
    async def async_send_command(self, sid: str, command: str) -> None:
        """Publish start/stop/restart for a server."""
        await mqtt.async_publish(
            self.hass, self.server_command_topic(sid), command, qos=0, retain=False
        )

    async def async_set_model(self, sid: str, model: str) -> None:
        """Publish a model switch for a server."""
        await mqtt.async_publish(
            self.hass, self.server_model_set_topic(sid), model, qos=0, retain=False
        )
