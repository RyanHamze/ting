"""Binary sensors: fire hazard, power-quality hazard, and stream health."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TingConfigEntry, TingCoordinator
from .entity import TingEntity
from .models import DeviceState


@dataclass(frozen=True, kw_only=True)
class TingBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[DeviceState, TingCoordinator], bool | None]


BINARY_SENSORS: tuple[TingBinaryDescription, ...] = (
    TingBinaryDescription(
        key="fire_hazard", translation_key="fire_hazard",
        device_class=BinarySensorDeviceClass.SAFETY,
        value=lambda s, _c: s.hazard.is_fire,
    ),
    TingBinaryDescription(
        key="power_quality_hazard", translation_key="power_quality_hazard",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=lambda s, _c: s.hazard.overall in ("power_quality_hazard", "elevated_suspicious"),
    ),
    TingBinaryDescription(
        key="learning_mode", translation_key="learning_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda s, _c: s.hazard.learning_mode,
    ),
    TingBinaryDescription(
        key="frozen_pipe_risk", translation_key="frozen_pipe_risk",
        device_class=BinarySensorDeviceClass.COLD,
        entity_registry_enabled_default=False,
        value=lambda s, _c: s.frozen_pipe,
    ),
    TingBinaryDescription(
        key="stream_connected", translation_key="stream_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda s, c: c.stream_connected(s.serial),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        TingBinarySensor(coordinator, serial, description)
        for serial in (coordinator.data or {})
        for description in BINARY_SENSORS
    )


class TingBinarySensor(TingEntity, BinarySensorEntity):
    entity_description: TingBinaryDescription

    def __init__(self, coordinator: TingCoordinator, serial: str,
                 description: TingBinaryDescription) -> None:
        super().__init__(coordinator, serial)
        self.entity_description = description
        self._attr_unique_id = f"{serial}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.device, self.coordinator)

    @property
    def available(self) -> bool:
        # The stream sensor stays available even when the account briefly drops.
        if self.entity_description.key == "stream_connected":
            return self.coordinator.last_update_success
        return super().available
