"""The data coordinator: REST polling plus the live voltage stream.

REST is polled on ``scan_interval`` for hazard status, temperature, outage risk
and recent notifications. The SignalR stream pushes live voltage between polls;
those pushes are throttled to ``voltage_publish_interval`` so the recorder is
not flooded by the ~4 Hz feed.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TingApi, TingApiError
from .auth.identity import AuthHold, AuthRetry, IdentityManager
from .const import (
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VOLTAGE_PUBLISH_INTERVAL,
    DOMAIN,
)
from .models import DeviceState, VoltageReading
from .stream import TingStream

log = logging.getLogger(__name__)

type TingConfigEntry = ConfigEntry[TingCoordinator]


class TingCoordinator(DataUpdateCoordinator[dict[str, DeviceState]]):
    """Owns auth, the REST client and the stream for one Ting account."""

    def __init__(self, hass: HomeAssistant, entry: TingConfigEntry) -> None:
        self.entry = entry
        scan = entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass, log, name=DOMAIN,
            update_interval=timedelta(seconds=scan),
        )
        self._publish_interval = entry.options.get(
            "voltage_publish_interval", DEFAULT_VOLTAGE_PUBLISH_INTERVAL)
        session = async_get_clientsession(hass)
        self.identities = IdentityManager(
            session,
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            refresh_token=entry.data.get(CONF_REFRESH_TOKEN),
            on_tokens=self._save_refresh_token,
        )
        self._api = TingApi(session)
        self._stream = TingStream(
            session, self.identities, self._on_reading, self._on_connection)
        self._live: dict[str, VoltageReading] = {}
        self._voltage_dirty = False
        self._publish_handle = None

    async def _save_refresh_token(self, token: str | None) -> None:
        data = {**self.entry.data, CONF_REFRESH_TOKEN: token}
        self.hass.config_entries.async_update_entry(self.entry, data=data)

    async def _async_update_data(self) -> dict[str, DeviceState]:
        try:
            identity = await self.identities.get()
            try:
                states = await self._api.devices(
                    identity.user_id, identity.access_token, identity.api_key)
                notes = await self._api.notifications(
                    identity.user_id, identity.access_token, identity.api_key)
            except TingApiError as err:
                if not err.auth:
                    raise UpdateFailed(str(err)) from err
                # Token stale — renew once and retry.
                await self.identities.invalidate()
                identity = await self.identities.get(force=True)
                states = await self._api.devices(
                    identity.user_id, identity.access_token, identity.api_key)
                notes = await self._api.notifications(
                    identity.user_id, identity.access_token, identity.api_key)
        except AuthHold as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except AuthRetry as err:
            raise UpdateFailed(str(err)) from err
        except TingApiError as err:
            raise UpdateFailed(str(err)) from err

        # Attach notifications and carry over the latest live voltage.
        by_serial: dict[str, list] = {}
        for note in notes:
            by_serial.setdefault(note.serial or "", []).append(note)
        for serial, state in states.items():
            state.notifications = by_serial.get(serial, []) or by_serial.get("", [])
            if serial in self._live:
                state.voltage = self._live[serial]

        if states:
            self._stream.set_serials(set(states))
        return states

    @callback
    def _on_reading(self, serial: str, reading: VoltageReading) -> None:
        """A live reading arrived; merge and publish (throttled)."""
        prev = self._live.get(serial)
        if prev is not None:  # keep fields the latest frame didn't carry
            reading.frequency = reading.frequency if reading.frequency is not None else prev.frequency
            reading.thd = reading.thd if reading.thd is not None else prev.thd
            if reading.voltage is None:
                reading.voltage = prev.voltage
                reading.ts_ms = prev.ts_ms
        self._live[serial] = reading
        if self.data and serial in self.data:
            self.data[serial].voltage = reading
        self._schedule_publish()

    @callback
    def _schedule_publish(self) -> None:
        if self._publish_handle is not None:
            self._voltage_dirty = True
            return
        self.async_set_updated_data(self.data)
        self._publish_handle = self.hass.loop.call_later(
            self._publish_interval, self._publish_timer)

    @callback
    def _publish_timer(self) -> None:
        self._publish_handle = None
        if self._voltage_dirty:
            self._voltage_dirty = False
            self.async_set_updated_data(self.data)

    @callback
    def _on_connection(self, serial: str, connected: bool) -> None:
        log.debug("%s: stream %s", serial, "connected" if connected else "disconnected")
        self.async_update_listeners()

    def stream_connected(self, serial: str) -> bool:
        return self._stream.is_connected(serial)

    async def async_shutdown(self) -> None:
        if self._publish_handle is not None:
            self._publish_handle.cancel()
            self._publish_handle = None
        await self._stream.stop()
        await super().async_shutdown()
