"""An event entity that fires on each new Ting notification/alert."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import NOTIFICATION_EVENT_TYPES
from .coordinator import TingConfigEntry, TingCoordinator
from .entity import TingEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        TingAlertEvent(coordinator, serial) for serial in (coordinator.data or {}))


class TingAlertEvent(TingEntity, EventEntity):
    _attr_translation_key = "alert"
    _attr_event_types = list(NOTIFICATION_EVENT_TYPES)

    def __init__(self, coordinator: TingCoordinator, serial: str) -> None:
        super().__init__(coordinator, serial)
        self._attr_unique_id = f"{serial}_alert"
        self._last_id: str | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Prime with the newest existing note so we don't replay history.
        notes = self.device.notifications
        if notes:
            self._last_id = notes[0].id

    @callback
    def _handle_coordinator_update(self) -> None:
        notes = self.device.notifications
        if notes and notes[0].id != self._last_id:
            note = notes[0]
            self._last_id = note.id
            event_type = note.event_type if note.event_type in NOTIFICATION_EVENT_TYPES else "unknown"
            self._trigger_event(event_type, {
                "id": note.id,
                "title": note.title,
                "message": note.message,
                "category": note.category,
                "timestamp_ms": note.ts_ms,
            })
        super()._handle_coordinator_update()
