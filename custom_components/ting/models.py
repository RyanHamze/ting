"""Typed data models for the Ting integration.

These describe what we read from the REST API and the live stream, independent
of Home Assistant so they can be unit-tested on their own.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class VoltageReading:
    """The latest live electrical reading for one device (from the stream)."""

    voltage: float | None = None
    voltage_hi: float | None = None
    voltage_lo: float | None = None
    average_peaks_max: float | None = None  # Ting "Hi-Fi"
    frequency: float | None = None
    thd: float | None = None  # ratio, 0.03 = 3%
    ts_ms: int | None = None  # the reading's own sample time


@dataclass
class HazardStatus:
    """Derived fire/power-quality hazard state for one device."""

    overall: str = "unknown"  # one of const.HAZARD_STATES
    efh_status: str | None = None
    ufh_status: str | None = None
    efh_level: float | None = None
    ufh_level: float | None = None
    learning_mode: bool = False
    is_fire: bool = False
    power_quality: bool = False
    message: str | None = None


@dataclass
class TingNotification:
    """One alert from the notification history."""

    id: str
    serial: str | None
    ts_ms: int
    event_type: str
    category: str | None = None
    title: str | None = None
    message: str | None = None

    @property
    def timestamp_s(self) -> float:
        return self.ts_ms / 1000


@dataclass
class DeviceState:
    """Everything known about one Ting sensor, merged from all sources."""

    serial: str
    name: str | None = None
    firmware: str | None = None
    site_id: str | None = None
    hazard: HazardStatus = field(default_factory=HazardStatus)
    outdoor_c: float | None = None
    outage_risk: float | None = None
    frozen_pipe: bool | None = None
    voltage: VoltageReading = field(default_factory=VoltageReading)
    notifications: list[TingNotification] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        return self.name or f"Ting {self.serial}"
