"""Sensors for each Ting device: live voltage, hazard status, and more."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfFrequency,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import TingConfigEntry, TingCoordinator
from .entity import TingEntity
from .models import DeviceState


@dataclass(frozen=True, kw_only=True)
class TingSensorDescription(SensorEntityDescription):
    value: Callable[[DeviceState], float | str | datetime | None]


def _hazard_label(state: DeviceState) -> str:
    return state.hazard.overall


def _latest_note_time(state: DeviceState) -> datetime | None:
    if not state.notifications:
        return None
    return dt_util.utc_from_timestamp(state.notifications[0].timestamp_s)


def _voltage_ts(state: DeviceState) -> datetime | None:
    ms = state.voltage.ts_ms
    return dt_util.utc_from_timestamp(ms / 1000) if ms else None


SENSORS: tuple[TingSensorDescription, ...] = (
    TingSensorDescription(
        key="voltage", translation_key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
        value=lambda s: s.voltage.voltage,
    ),
    TingSensorDescription(
        key="voltage_hi", translation_key="voltage_hi",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value=lambda s: s.voltage.voltage_hi,
    ),
    TingSensorDescription(
        key="voltage_lo", translation_key="voltage_lo",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value=lambda s: s.voltage.voltage_lo,
    ),
    TingSensorDescription(
        key="frequency", translation_key="frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2,
        entity_registry_enabled_default=False,
        value=lambda s: s.voltage.frequency,
    ),
    TingSensorDescription(
        key="thd", translation_key="thd",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value=lambda s: None if s.voltage.thd is None else round(s.voltage.thd * 100, 2),
    ),
    TingSensorDescription(
        key="hazard_status", translation_key="hazard_status",
        device_class=SensorDeviceClass.ENUM,
        options=["no_hazards", "learning", "reviewed_not_fire", "elevated_suspicious",
                 "power_quality_hazard", "fire_hazard", "unknown"],
        value=_hazard_label,
    ),
    TingSensorDescription(
        key="outage_risk", translation_key="outage_risk",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0,
        value=lambda s: s.outage_risk,
    ),
    TingSensorDescription(
        key="outdoor_temperature", translation_key="outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value=lambda s: s.outdoor_c,
    ),
    TingSensorDescription(
        key="last_notification", translation_key="last_notification",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=_latest_note_time,
    ),
    TingSensorDescription(
        key="voltage_updated", translation_key="voltage_updated",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value=_voltage_ts,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        TingSensor(coordinator, serial, description)
        for serial in (coordinator.data or {})
        for description in SENSORS
    )


class TingSensor(TingEntity, SensorEntity):
    entity_description: TingSensorDescription

    def __init__(self, coordinator: TingCoordinator, serial: str,
                 description: TingSensorDescription) -> None:
        super().__init__(coordinator, serial)
        self.entity_description = description
        self._attr_unique_id = f"{serial}_{description.key}"

    @property
    def native_value(self) -> float | str | datetime | None:
        return self.entity_description.value(self.device)
