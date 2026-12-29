# Anvil-LLM for Home Assistant

A HACS-compatible custom integration that connects Home Assistant to the **Anvil-LLM Home Assistant (MQTT) plugin** (v1.2.1 and v1.3.0). It shows host and per-server status and lets you start, stop and restart servers and switch models, all through your existing MQTT broker.

Unlike raw MQTT discovery, this integration is configured from the UI, groups everything under one device, adds connectivity and running binary sensors, exposes services for automations, and discovers servers as they appear.

## Requirements

- Home Assistant 2024.6 or newer
- The **MQTT** integration set up in Home Assistant
- Anvil-LLM with its **Home Assistant** MQTT plugin enabled and pointing at the same broker

## Installation

### HACS (recommended)

Anvil-LLM is in the default HACS store.

1. In Home Assistant, open **HACS** and search for **Anvil-LLM**.
2. Open it, select **Download**, and restart Home Assistant.

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Benny254565&repository=ha-anvil-llm&category=integration)

### HACS (custom repository, fallback)

Only needed if Anvil-LLM doesn't show up in your HACS search yet.

1. In HACS, open the three-dot menu and choose **Custom repositories**.
2. Add `https://github.com/Benny254565/ha-anvil-llm` with category **Integration**.
3. Install **Anvil-LLM** and restart Home Assistant.

### Manual

1. Copy the `custom_components/anvil_llm` folder into your Home Assistant `config/custom_components/` directory (create `custom_components` if it doesn't exist).
2. Restart Home Assistant.

### Add the integration

Go to **Settings → Devices & services → Add integration → Anvil-LLM** and fill in:

| Field | Default | Must match in Anvil |
| --- | --- | --- |
| Name | `Anvil-LLM` | – (device name in HA) |
| Base topic | `anvil_llm` | plugin `base_topic` |
| Node ID | `anvil_llm` | plugin `node_id` |
| Discovery prefix | `homeassistant` | plugin `discovery_prefix` |

**Options** (Configure on the integration) let you change the discovery prefix and add a fallback model list (comma or newline separated) for the Model selector.

## Avoiding duplicate entities

Anvil's plugin also publishes Home Assistant **MQTT discovery** messages, so HA's built-in MQTT integration may create its own Anvil-LLM entities as well. This integration listens to those discovery messages **passively** to fill the Model dropdown; it never republishes them. To avoid duplicates, either:

- Remove the auto-discovered Anvil-LLM device under **Settings → Devices & services → MQTT → devices**. It can come back when Anvil republishes discovery, so if that happens, disable those MQTT entities in the entity registry instead; or
- Keep both, but disable the duplicates you don't want in the entity registry.

Don't run Anvil's plugin alongside Anvil's built-in MQTT bridge; they publish the same topics.

## Entities

All entities belong to one **Anvil-LLM** device and become unavailable when Anvil reports `offline` on `{base_topic}/availability`. The connectivity sensor stays available so it can show the offline state.

**Host** (from `{base_topic}/state`)

| Entity | Notes |
| --- | --- |
| `sensor.<name>_cpu`, `_ram`, `_gpu`, `_vram` | %, GPU/VRAM are combined across all GPUs on plugin v1.3.0; unknown when Anvil reports `null` (no GPU) |
| `sensor.<name>_generation_speed` | tok/s |
| `sensor.<name>_prompt_speed`, `sensor.<name>_active_requests` | tok/s and count; enabled by default (live values from plugin v1.3.0, always 0 on v1.2.1). If you enabled them earlier they stay as they are |
| `sensor.<name>_avg_token_generation`, `sensor.<name>_avg_prompt_processing` | tok/s, rolling averages from plugin v1.3.0 |
| `sensor.<name>_gpu_count` | number of GPUs, diagnostic (plugin v1.3.0) |
| `sensor.<name>_active_model` | |
| `sensor.<name>_server_status` | running / loading / error / idle |
| `binary_sensor.<name>_connectivity` | online / offline |

**Per GPU** (created automatically for each `{base_topic}/gpu/<index>/state`, plugin v1.3.0)

| Entity | Notes |
| --- | --- |
| `sensor.<name>_gpu_<index>_utilization` | % |
| `sensor.<name>_gpu_<index>_vram` | %, attributes `vram_used_mb`, `vram_total_mb` |
| `sensor.<name>_gpu_<index>_temperature` | °C |
| `sensor.<name>_gpu_<index>_power` | W, attribute `power_limit_w` |
| `sensor.<name>_gpu_<index>_vram_used` | MB, diagnostic, disabled by default |

All per-GPU sensors have attributes `gpu_index` and `gpu_name`.

**Per server** (created automatically for each `{base_topic}/server/<id>/...`)

| Entity | Notes |
| --- | --- |
| `sensor.<name>_<server>_status` | attributes: `server_id`, `name`, `model`, `port` |
| `binary_sensor.<name>_<server>_running` | on when status is `running` |
| `button.<name>_<server>_start` / `_stop` / `_restart` | publishes to `{base_topic}/server/<id>/command` |
| `select.<name>_<server>_model` | publishes to `{base_topic}/server/<id>/model/set`; options come from Anvil's discovery message, plus the current model and any fallback models. **Switching models is an Anvil-LLM Pro feature**; on Free, Anvil logs the request and ignores it. |

## Services

| Service | Fields |
| --- | --- |
| `anvil_llm.start_server` | `server_id` (ID or server name), `config_entry_id` (optional) |
| `anvil_llm.stop_server` | same |
| `anvil_llm.restart_server` | same |
| `anvil_llm.switch_model` | `server_id`, `model`, `config_entry_id` (optional) |

```yaml
action: anvil_llm.restart_server
data:
  server_id: Primary
```

## Multiple Anvil hosts

Add one integration entry per Anvil host. Each host in Anvil must use a distinct `base_topic` and `node_id`. Give each entry a different name, and pass `config_entry_id` in service calls when more than one host is configured.

## Dashboard

`dashboards/anvil-llm-dashboard.yaml` is a ready-made view using only standard cards. Open a dashboard, choose **Edit dashboard → ⋮ → Raw configuration editor**, and add it under `views:`. Entity IDs assume the default name and a server called "Primary"; adjust them if yours differ.

## Notes

- Plugin v1.2.1 reports only the first GPU (`gpus[0]`) and no per-GPU topics, so per-GPU sensors and the new host sensors are only created/filled with plugin v1.3.0 or newer.
- The plugin doesn't publish fan or IPMI telemetry.

## License

MIT
