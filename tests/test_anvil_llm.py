"""Unit tests for the Anvil-LLM Home Assistant integration."""

from __future__ import annotations

import asyncio
import json
import sys
import types

import pytest

import conftest
from custom_components.anvil_llm import (
    binary_sensor,
    button,
    config_flow,
    coordinator as coord_mod,
    select,
    sensor,
)
from custom_components.anvil_llm.coordinator import (
    AnvilCoordinator,
    parse_availability,
    parse_json_object,
    parse_model_list,
    split_server_topic,
    topic_id,
)

AnvilInit = __import__("custom_components.anvil_llm", fromlist=["x"])


def run(coro):
    return asyncio.run(coro)


class FakeServices:
    def __init__(self):
        self.registered = {}

    def has_service(self, domain, service):
        return (domain, service) in self.registered

    def async_register(self, domain, service, handler, schema=None):
        self.registered[(domain, service)] = (handler, schema)

    def async_remove(self, domain, service):
        self.registered.pop((domain, service), None)


class FakeConfigEntries:
    def __init__(self):
        self.forwarded = []

    async def async_forward_entry_setups(self, entry, platforms):
        self.forwarded.append([str(p) for p in platforms])

    async def async_unload_platforms(self, entry, platforms):
        return True

    async def async_reload(self, entry_id):
        return True


class FakeHass:
    def __init__(self, components=("mqtt",)):
        self.data = {}
        self.services = FakeServices()
        self.config_entries = FakeConfigEntries()
        self.config = types.SimpleNamespace(components=set(components))


class Mqtt:
    """In-memory MQTT bus working with both stubbed and real HA."""

    def __init__(self):
        self.subs = []
        self.published = []

    async def async_subscribe(self, hass, topic, cb, *a, **k):
        import re

        entry = [topic, cb, True]
        self.subs.append(entry)

        def unsub():
            entry[2] = False

        return unsub

    async def async_publish(self, hass, topic, payload, qos=0, retain=False, **k):
        self.published.append((topic, payload, retain))

    def deliver(self, topic, payload):
        import re

        msg = types.SimpleNamespace(topic=topic, payload=payload)
        for pattern, cb, active in list(self.subs):
            if not active:
                continue
            rx = "^" + re.escape(pattern).replace(r"\+", "[^/]+").replace(r"\#", ".*") + "$"
            if re.match(rx, topic):
                cb(msg)

    @property
    def active(self):
        return [s[0] for s in self.subs if s[2]]


@pytest.fixture
def mqtt_bus(monkeypatch):
    from homeassistant.components import mqtt

    bus = Mqtt()
    monkeypatch.setattr(mqtt, "async_subscribe", bus.async_subscribe)
    monkeypatch.setattr(mqtt, "async_publish", bus.async_publish)
    return bus


def make_entry(**kw):
    from homeassistant.config_entries import ConfigEntry

    data = {"base_topic": "anvil_llm", "node_id": "anvil_llm", "discovery_prefix": "homeassistant"}
    data.update(kw.pop("data", {}))
    try:
        return ConfigEntry(data=data, options=kw.get("options", {}), title="Anvil-LLM", entry_id="entry1")
    except TypeError:
        e = ConfigEntry.__new__(ConfigEntry)
        e.data, e.options, e.title, e.entry_id = data, kw.get("options", {}), "Anvil-LLM", "entry1"
        e.async_on_unload = lambda f: None
        e.add_update_listener = lambda f: (lambda: None)
        return e


@pytest.fixture
def setup(mqtt_bus):
    hass = FakeHass()
    entry = make_entry()
    c = AnvilCoordinator(hass, entry)
    run(c.async_start())
    return hass, entry, c, mqtt_bus


HOST = {
    "cpu": 12.4,
    "ram": 45.2,
    "gpu": 80.0,
    "vram": 62.5,
    "tg_tps": 34.2,
    "pp_tps": 0,
    "active_requests": 0,
    "active_model": "Qwen4-35B-A3B-Q4_K_M",
    "server_status": "running",
}
SERVER = {"status": "running", "name": "Primary", "model": "Qwen4-35B-A3B-Q4_K_M", "port": 1235}


# ---------------------------------------------------------------- parsing
def test_parse_json_object_valid_and_bytes():
    assert parse_json_object(json.dumps(HOST)) == HOST
    assert parse_json_object(json.dumps(HOST).encode()) == HOST


@pytest.mark.parametrize("bad", ["", "   ", "{not json", "[1,2]", "42", '"str"', None, b"\xff\xfe{"])
def test_parse_json_object_invalid(bad):
    assert parse_json_object(bad) is None


def test_availability_parsing():
    assert parse_availability("online") is True
    assert parse_availability(b"online") is True
    assert parse_availability(" online\n") is True
    assert parse_availability("offline") is False
    assert parse_availability("") is False


def test_topic_id_matches_anvil():
    assert topic_id("anvil llm!") == "anvilllm"
    assert topic_id("a.b/c-d_e") == "abc-d_e"
    assert topic_id("///") == "anvil_llm"
    assert len(topic_id("x" * 100)) == 64


def test_split_server_topic():
    assert split_server_topic("anvil_llm/server/s1/state", "anvil_llm") == ("s1", "state")
    assert split_server_topic("anvil_llm/server/s1/model", "anvil_llm") == ("s1", "model")
    assert split_server_topic("anvil_llm/server/s1/model/set", "anvil_llm") is None
    assert split_server_topic("other/server/s1/state", "anvil_llm") is None


def test_parse_model_list():
    assert parse_model_list("a, b\nc, a, ") == ["a", "b", "c"]
    assert parse_model_list(["x", "y"]) == ["x", "y"]
    assert parse_model_list(None) == []


# ------------------------------------------------------------- coordinator
def test_subscriptions(setup):
    _, _, _, bus = setup
    assert set(bus.active) == {
        "anvil_llm/availability",
        "anvil_llm/state",
        "anvil_llm/server/+/state",
        "anvil_llm/server/+/model",
        "homeassistant/select/anvil_llm/+/config",
    }


def test_host_state_and_sensors(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/availability", "online")
    bus.deliver("anvil_llm/state", json.dumps(HOST))
    sensors = {d.key: sensor.AnvilHostSensor(c, d) for d in sensor.HOST_SENSORS}
    assert len(sensors) == 9
    assert sensors["cpu"].native_value == 12.4
    assert sensors["tg_tps"].native_value == 34.2
    assert sensors["active_model"].native_value == "Qwen4-35B-A3B-Q4_K_M"
    assert sensors["server_status"].native_value == "running"
    assert sensors["cpu"].available is True
    assert sensors["cpu"].entity_description.native_unit_of_measurement == "%"
    assert sensors["tg_tps"].entity_description.native_unit_of_measurement == "tok/s"


def test_null_gpu_vram(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/state", json.dumps({**HOST, "gpu": None, "vram": None}))
    sensors = {d.key: sensor.AnvilHostSensor(c, d) for d in sensor.HOST_SENSORS}
    assert sensors["gpu"].native_value is None
    assert sensors["vram"].native_value is None
    assert sensors["cpu"].native_value == 12.4


def test_invalid_json_keeps_previous(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/state", json.dumps(HOST))
    bus.deliver("anvil_llm/state", "{broken")
    bus.deliver("anvil_llm/state", "[1]")
    assert c.host_state == HOST
    bus.deliver("anvil_llm/server/s1/state", json.dumps(SERVER))
    bus.deliver("anvil_llm/server/s1/state", "nope{")
    assert c.servers["s1"] == SERVER


def test_availability_lwt(setup):
    _, _, c, bus = setup
    conn = binary_sensor.AnvilConnectivitySensor(c)
    host = sensor.AnvilHostSensor(c, sensor.HOST_SENSORS[0])
    assert conn.is_on is None
    assert host.available is False
    bus.deliver("anvil_llm/availability", "online")
    assert conn.is_on is True and host.available is True
    bus.deliver("anvil_llm/availability", "offline")
    assert conn.is_on is False and host.available is False
    assert conn.available is True


def test_listener_updates(setup):
    _, _, c, bus = setup
    host = sensor.AnvilHostSensor(c, sensor.HOST_SENSORS[0])
    run(host.async_added_to_hass())
    # base Entity in real HA has async_added_to_hass; register manually if needed
    remove = c.async_add_listener(host._handle_coordinator_update)
    bus.deliver("anvil_llm/state", json.dumps(HOST))
    assert host.writes >= 1
    remove()


def test_dynamic_server_discovery(setup):
    hass, entry, c, bus = setup
    new = []
    from homeassistant.helpers.dispatcher import async_dispatcher_connect

    async_dispatcher_connect(hass, "anvil_llm_new_server_entry1", new.append)
    bus.deliver("anvil_llm/server/s1/state", json.dumps(SERVER))
    bus.deliver("anvil_llm/server/s2/state", json.dumps({**SERVER, "name": "Second", "status": "stopped"}))
    bus.deliver("anvil_llm/server/s1/state", json.dumps({**SERVER, "status": "loading"}))
    assert new == ["s1", "s2"]
    assert c.server_ids() == ["s1", "s2"]
    st = sensor.AnvilServerStatusSensor(c, "s1")
    assert st.native_value == "loading"
    attrs = st.extra_state_attributes
    assert attrs == {"server_id": "s1", "name": "Primary", "model": "Qwen4-35B-A3B-Q4_K_M", "port": 1235}
    assert st._attr_translation_placeholders == {"server": "Primary"}


def test_server_running_binary(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/server/s1/state", json.dumps(SERVER))
    r = binary_sensor.AnvilServerRunningSensor(c, "s1")
    assert r.is_on is True
    bus.deliver("anvil_llm/server/s1/state", json.dumps({**SERVER, "status": "stopped"}))
    assert r.is_on is False
    assert binary_sensor.AnvilServerRunningSensor(c, "unknown").is_on is None


def test_model_topic_discovers_server(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/server/s3/model", "Llama-3")
    assert "s3" in c.server_ids()
    assert c.current_model("s3") == "Llama-3"
    bus.deliver("anvil_llm/server/s3/model", "")
    assert c.current_model("s3") is None


def test_buttons_publish(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/server/s1/state", json.dumps(SERVER))
    btns = [button.AnvilServerButton(c, "s1", cmd, key, icon) for cmd, key, icon in button.BUTTONS]
    for b in btns:
        run(b.async_press())
    assert bus.published == [
        ("anvil_llm/server/s1/command", "start", False),
        ("anvil_llm/server/s1/command", "stop", False),
        ("anvil_llm/server/s1/command", "restart", False),
    ]


def _discovery(options, sid="s1"):
    return json.dumps({"command_topic": f"anvil_llm/server/{sid}/model/set", "options": options})


def test_model_select_options_discovery(setup):
    _, _, c, bus = setup
    bus.deliver("anvil_llm/server/s1/state", json.dumps(SERVER))
    bus.deliver("anvil_llm/server/s1/model", "Qwen4-35B-A3B-Q4_K_M")
    bus.deliver("homeassistant/select/anvil_llm/s1_model/config", _discovery(["ModelA", "Qwen4-35B-A3B-Q4_K_M"]))
    sel = select.AnvilModelSelect(c, "s1")
    assert sel.options == ["ModelA", "Qwen4-35B-A3B-Q4_K_M"]
    assert sel.current_option == "Qwen4-35B-A3B-Q4_K_M"
    run(sel.async_select_option("ModelA"))
    assert bus.published == [("anvil_llm/server/s1/model/set", "ModelA", False)]


def test_model_select_ignores_other_devices_and_bad_config(setup):
    _, _, c, bus = setup
    bus.deliver("homeassistant/select/other_node/s1_model/config", _discovery(["X"]))
    bus.deliver("homeassistant/select/anvil_llm/s1_model/config", "{bad")
    bus.deliver("homeassistant/select/anvil_llm/s1_status/config", _discovery(["Y"]))
    assert c.model_options == {}
    # placeholder only
    bus.deliver("homeassistant/select/anvil_llm/s2_model/config", _discovery(["(no models)"]))
    assert c.options_for("s2") == ["(no models)"]


def test_model_select_current_added_and_fallback():
    hass = FakeHass()
    entry = make_entry(options={"fallback_models": "Fallback1, Fallback2"})
    # ConfigEntry stub may not accept options kw; set directly
    entry.options = {"fallback_models": "Fallback1, Fallback2"}
    c = AnvilCoordinator(hass, entry)
    c.server_models["s1"] = "Current"
    c.model_options["s1"] = ["A", "(no models)"]
    assert c.options_for("s1") == ["A", "Fallback1", "Fallback2", "Current"]


def test_custom_topics_and_node(mqtt_bus):
    hass = FakeHass()
    entry = make_entry(data={"base_topic": "anvil/box2", "node_id": "Box 2", "discovery_prefix": "ha"})
    c = AnvilCoordinator(hass, entry)
    run(c.async_start())
    assert "anvil/box2/server/+/state" in mqtt_bus.active
    assert "ha/select/Box2/+/config" in mqtt_bus.active
    mqtt_bus.deliver("anvil/box2/server/p/state", json.dumps(SERVER))
    assert c.server_ids() == ["p"]


def test_stop_unsubscribes(setup):
    _, _, c, bus = setup
    c.async_stop()
    assert bus.active == []
    bus.deliver("anvil_llm/state", json.dumps(HOST))
    assert c.host_state == {}


# ------------------------------------------------------------- setup/services
def test_setup_and_unload_entry(mqtt_bus):
    hass = FakeHass()
    entry = make_entry()
    entry._unload = []
    entry.async_on_unload = entry._unload.append
    assert run(AnvilInit.async_setup_entry(hass, entry)) is True
    assert entry.entry_id in hass.data["anvil_llm"]
    assert len(mqtt_bus.active) == 5
    assert hass.config_entries.forwarded == [["binary_sensor", "button", "select", "sensor"]]
    assert len(hass.services.registered) == 4
    assert run(AnvilInit.async_unload_entry(hass, entry)) is True
    assert mqtt_bus.active == []
    assert hass.services.registered == {}


def _setup_with_server(mqtt_bus):
    hass = FakeHass()
    entry = make_entry()
    entry.async_on_unload = lambda f: None
    run(AnvilInit.async_setup_entry(hass, entry))
    mqtt_bus.deliver("anvil_llm/server/s1/state", json.dumps(SERVER))
    return hass


def _call(hass, service, data):
    from homeassistant.core import ServiceCall

    handler, schema = hass.services.registered[("anvil_llm", service)]
    try:
        call = ServiceCall(data)
    except TypeError:
        call = ServiceCall.__new__(ServiceCall)
        call.data = data
    if schema is not None:
        call.data = schema(data)
    return run(handler(call))


def test_services_commands(mqtt_bus):
    hass = _setup_with_server(mqtt_bus)
    _call(hass, "start_server", {"server_id": "s1"})
    _call(hass, "stop_server", {"server_id": "Primary"})
    _call(hass, "restart_server", {"server_id": "s1"})
    _call(hass, "switch_model", {"server_id": "s1", "model": "ModelB"})
    assert mqtt_bus.published == [
        ("anvil_llm/server/s1/command", "start", False),
        ("anvil_llm/server/s1/command", "stop", False),
        ("anvil_llm/server/s1/command", "restart", False),
        ("anvil_llm/server/s1/model/set", "ModelB", False),
    ]


def test_service_unknown_server(mqtt_bus):
    from homeassistant.exceptions import ServiceValidationError

    hass = _setup_with_server(mqtt_bus)
    with pytest.raises(ServiceValidationError):
        _call(hass, "start_server", {"server_id": "nope"})
    with pytest.raises(ServiceValidationError):
        _call(hass, "start_server", {"server_id": "s1", "config_entry_id": "missing"})


# ------------------------------------------------------------- config flow
def _flow(components=("mqtt",), entries=()):
    f = config_flow.AnvilLLMConfigFlow()
    f.hass = FakeHass(components)
    f._entries = list(entries)
    f._async_current_entries = lambda: f._entries
    return f


def test_config_flow_defaults_form():
    res = run(_flow().async_step_user())
    assert res["type"] == "form" and res["step_id"] == "user"
    defaults = {str(k): k.default() for k in res["data_schema"].schema}
    assert defaults == {
        "name": "Anvil-LLM",
        "base_topic": "anvil_llm",
        "node_id": "anvil_llm",
        "discovery_prefix": "homeassistant",
    }


def test_config_flow_mqtt_not_loaded():
    res = run(_flow(components=()).async_step_user())
    assert res == {"type": "abort", "reason": "mqtt_not_loaded"}


def test_config_flow_create_entry():
    res = run(
        _flow().async_step_user(
            {"name": "Box 2", "base_topic": "/anvil2/", "node_id": "anvil2", "discovery_prefix": "homeassistant"}
        )
    )
    assert res["type"] == "create_entry"
    assert res["title"] == "Box 2"
    assert res["data"] == {"base_topic": "anvil2", "node_id": "anvil2", "discovery_prefix": "homeassistant"}


@pytest.mark.parametrize(
    "field,value",
    [("base_topic", "a/+/b"), ("base_topic", ""), ("base_topic", "a//b"), ("discovery_prefix", "home#"), ("node_id", "a/b")],
)
def test_config_flow_invalid(field, value):
    data = {"name": "x", "base_topic": "anvil_llm", "node_id": "anvil_llm", "discovery_prefix": "homeassistant"}
    data[field] = value
    res = run(_flow().async_step_user(data))
    assert res["type"] == "form"
    assert field in res["errors"]


def test_config_flow_duplicate_base_topic():
    existing = make_entry()
    res = run(
        _flow(entries=[existing]).async_step_user(
            {"name": "Again", "base_topic": "anvil_llm", "node_id": "other", "discovery_prefix": "homeassistant"}
        )
    )
    assert res == {"type": "abort", "reason": "already_configured"}
    res = run(
        _flow(entries=[existing]).async_step_user(
            {"name": "Second", "base_topic": "anvil_2", "node_id": "anvil_2", "discovery_prefix": "homeassistant"}
        )
    )
    assert res["type"] == "create_entry"


def test_options_flow():
    entry = make_entry()
    flow = config_flow.AnvilLLMConfigFlow.async_get_options_flow(entry)
    flow.config_entry = entry
    res = run(flow.async_step_init())
    assert res["type"] == "form"
    res = run(flow.async_step_init({"discovery_prefix": "ha/", "fallback_models": " A, B "}))
    assert res["type"] == "create_entry"
    assert res["data"] == {"discovery_prefix": "ha", "fallback_models": "A, B"}
    res = run(flow.async_step_init({"discovery_prefix": "+"}))
    assert res["errors"] == {"discovery_prefix": "invalid_topic"}
