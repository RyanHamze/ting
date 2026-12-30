"""Base entity: one Home Assistant device per Ting sensor."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TingCoordinator
from .models import DeviceState


class TingEntity(CoordinatorEntity[TingCoordinator]):
    """Shared device wiring for every Ting entity."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TingCoordinator, serial: str) -> None:
        super().__init__(coordinator)
        self._serial = serial
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer="Whisker Labs",
            model="Ting",
            name=self.device.display_name,
            serial_number=serial,
            sw_version=self.device.firmware,
        )

    @property
    def device(self) -> DeviceState:
        data = self.coordinator.data or {}
        return data.get(self._serial) or DeviceState(serial=self._serial)

    @property
    def available(self) -> bool:
        return super().available and self._serial in (self.coordinator.data or {})
