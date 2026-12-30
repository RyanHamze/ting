"""Diagnostics dump, with every secret redacted."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_API_KEY, CONF_PASSWORD, CONF_REFRESH_TOKEN, CONF_USERNAME
from .coordinator import TingConfigEntry

REDACT = {CONF_PASSWORD, CONF_REFRESH_TOKEN, CONF_API_KEY, CONF_USERNAME,
          "user_id", "serial", "serial_number", "site_id"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TingConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    devices = {
        serial: async_redact_data(asdict(state), REDACT)
        for serial, state in (coordinator.data or {}).items()
    }
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "options": dict(entry.options),
        "auth_held": coordinator.identities.held,
        "device_count": len(devices),
        "devices": list(devices.values()),
    }
