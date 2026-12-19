"""Test harness: uses real Home Assistant when installed, otherwise lightweight stubs."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

REAL_HA = importlib.util.find_spec("homeassistant") is not None


def _mod(name: str, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


if not REAL_HA:
    import enum
    from dataclasses import dataclass

    import voluptuous as vol

    ha = _mod("homeassistant")

    # core
    def callback(func):
        return func

    class HomeAssistant:  # noqa: D101
        pass

    class ServiceCall:  # noqa: D101
        def __init__(self, data):
            self.data = data

    _mod("homeassistant.core", HomeAssistant=HomeAssistant, ServiceCall=ServiceCall, callback=callback)

    # const
    class Platform(enum.StrEnum):
        BINARY_SENSOR = "binary_sensor"
        BUTTON = "button"
        SELECT = "select"
        SENSOR = "sensor"

    class EntityCategory(enum.StrEnum):
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    _mod(
        "homeassistant.const",
        CONF_NAME="name",
        PERCENTAGE="%",
        UnitOfTemperature=types.SimpleNamespace(CELSIUS="°C"),
        UnitOfPower=types.SimpleNamespace(WATT="W"),
        UnitOfInformation=types.SimpleNamespace(MEGABYTES="MB"),
        Platform=Platform,
        EntityCategory=EntityCategory,
    )

    # exceptions
    class HomeAssistantError(Exception):
        def __init__(self, *a, translation_domain=None, translation_key=None, translation_placeholders=None):
            super().__init__(*a)
            self.translation_key = translation_key

    class ServiceValidationError(HomeAssistantError):
        pass

    _mod("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, ServiceValidationError=ServiceValidationError)

    # config entries
    class ConfigEntry:
        def __init__(self, data=None, options=None, title="Anvil-LLM", entry_id="entry1"):
            self.data = data or {}
            self.options = options or {}
            self.title = title
            self.entry_id = entry_id
            self._unload = []

        def async_on_unload(self, f):
            self._unload.append(f)

        def add_update_listener(self, f):
            return lambda: None

    class ConfigFlow:
        def __init_subclass__(cls, domain=None, **kw):
            super().__init_subclass__(**kw)
            cls._domain = domain

        def __init__(self):
            self.hass = None
            self._unique_id = None
            self._entries = []

        def _async_current_entries(self):
            return self._entries

        async def async_set_unique_id(self, uid):
            self._unique_id = uid

        def _abort_if_unique_id_configured(self):
            for e in self._entries:
                if getattr(e, "unique_id", None) == self._unique_id:
                    raise AbortFlow("already_configured")

        def async_show_form(self, *, step_id, data_schema=None, errors=None):
            return {"type": "form", "step_id": step_id, "data_schema": data_schema, "errors": errors or {}}

        def async_create_entry(self, *, title, data):
            return {"type": "create_entry", "title": title, "data": data}

        def async_abort(self, *, reason):
            return {"type": "abort", "reason": reason}

    class AbortFlow(Exception):
        def __init__(self, reason):
            self.reason = reason

    class OptionsFlow:
        config_entry = None

        def async_show_form(self, *, step_id, data_schema=None, errors=None):
            return {"type": "form", "step_id": step_id, "data_schema": data_schema, "errors": errors or {}}

        def async_create_entry(self, *, title, data):
            return {"type": "create_entry", "title": title, "data": data}

    _mod(
        "homeassistant.config_entries",
        ConfigEntry=ConfigEntry,
        ConfigFlow=ConfigFlow,
        ConfigFlowResult=dict,
        OptionsFlow=OptionsFlow,
    )

    # dispatcher
    _subs: dict[str, list] = {}

    def async_dispatcher_connect(hass, signal, target):
        _subs.setdefault(signal, []).append(target)
        return lambda: _subs[signal].remove(target)

    def async_dispatcher_send(hass, signal, *args):
        for t in list(_subs.get(signal, [])):
            t(*args)

    _mod("homeassistant.helpers", )
    _mod("homeassistant.helpers.dispatcher", async_dispatcher_connect=async_dispatcher_connect, async_dispatcher_send=async_dispatcher_send)

    class DeviceInfo(dict):
        pass

    _mod("homeassistant.helpers.device_registry", DeviceInfo=DeviceInfo)

    class Entity:
        _attr_should_poll = True

        def __init__(self):
            self.hass = None
            self.writes = 0
            self._on_remove = []

        async def async_added_to_hass(self):
            pass

        def async_on_remove(self, f):
            self._on_remove.append(f)

        def async_write_ha_state(self):
            self.writes += 1

    _mod("homeassistant.helpers.entity", Entity=Entity)
    _mod("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)

    class _Sel(str):
        def __call__(self, v):
            return v
        def __init__(self, *a, **k):
            self.a, self.k = a, k

    class TextSelectorConfig(dict):
        def __init__(self, **k):
            super().__init__(**k)

    class TextSelectorType(enum.StrEnum):
        TEXT = "text"

    _mod("homeassistant.helpers.selector", TextSelector=_Sel, TextSelectorConfig=TextSelectorConfig, TextSelectorType=TextSelectorType)

    def string(value):
        if value is None:
            raise vol.Invalid("string value is None")
        return str(value)

    _mod("homeassistant.helpers.config_validation", string=string)

    # mqtt
    components = _mod("homeassistant.components")

    class MqttBus:
        def __init__(self):
            self.subs = []
            self.published = []

        async def async_subscribe(self, hass, topic, cb, *a, **k):
            entry = [topic, cb, True]
            self.subs.append(entry)

            def unsub():
                entry[2] = False

            return unsub

        async def async_publish(self, hass, topic, payload, qos=0, retain=False, **k):
            self.published.append((topic, payload, retain))

        async def deliver(self, topic, payload):
            import re

            msg = types.SimpleNamespace(topic=topic, payload=payload)
            for pattern, cb, active in list(self.subs):
                if not active:
                    continue
                rx = "^" + re.escape(pattern).replace(r"+", "[^/]+").replace(r"#", ".*") + "$"
                if re.match(rx, topic):
                    cb(msg)

        def active(self):
            return [s for s in self.subs if s[2]]

    BUS = MqttBus()
    mqtt = _mod(
        "homeassistant.components.mqtt",
        async_subscribe=BUS.async_subscribe,
        async_publish=BUS.async_publish,
    )
    components.mqtt = mqtt

    # platforms
    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription:
        key: str
        device_class: object = None
        entity_category: object = None
        entity_registry_enabled_default: bool = True
        icon: str | None = None
        native_unit_of_measurement: str | None = None
        state_class: object = None
        suggested_display_precision: int | None = None
        translation_key: str | None = None
        name: object = None

    class SensorStateClass(enum.StrEnum):
        MEASUREMENT = "measurement"

    class SensorDeviceClass(enum.StrEnum):
        TEMPERATURE = "temperature"
        POWER = "power"
        DATA_SIZE = "data_size"

    class SensorEntity:
        pass

    _mod(
        "homeassistant.components.sensor",
        SensorEntity=SensorEntity,
        SensorEntityDescription=SensorEntityDescription,
        SensorStateClass=SensorStateClass,
        SensorDeviceClass=SensorDeviceClass,
    )

    class BinarySensorDeviceClass(enum.StrEnum):
        CONNECTIVITY = "connectivity"
        RUNNING = "running"

    class BinarySensorEntity:
        pass

    _mod(
        "homeassistant.components.binary_sensor",
        BinarySensorEntity=BinarySensorEntity,
        BinarySensorDeviceClass=BinarySensorDeviceClass,
    )

    class ButtonEntity:
        pass

    _mod("homeassistant.components.button", ButtonEntity=ButtonEntity)

    class SelectEntity:
        pass

    _mod("homeassistant.components.select", SelectEntity=SelectEntity)
