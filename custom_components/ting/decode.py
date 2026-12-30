"""Decode Ting data-hub invocations and timestamps into plain readings.

The hub sends (about 4 Hz):
  updateComboBinaryData       args[0] = map (or a MessagePack blob of one):
                              Voltage, VoltageHi, VoltageLo, AveragePeaksMax, DataTimeUtc
  updateGraphMultiCategorical args[0] = list of {Category, Value, ObsTime};
                              categories frequency, thdMin/thdAvg/thdMax
  updateGraphMulti            repeats the categorical data; ignored

Field names are read by key, never by position. Adapted from the MIT-licensed
references (see CREDITS.md), chiefly sstangle73/ting-recorder.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import msgpack

COMBO_TARGET = "updateComboBinaryData"
CATEGORICAL_TARGET = "updateGraphMultiCategorical"
IGNORED_TARGETS = frozenset({"updateGraphMulti"})
COMBO_ELEMENT = "ComboBinaryData"
CATEGORIES = ("frequency", "thdMin", "thdAvg", "thdMax")


class Discarded(Exception):
    """A payload we could not use (bad shape, out-of-range, no timestamp)."""


@dataclass(frozen=True, slots=True)
class Combo:
    serial: str
    ts_ms: int
    voltage: float
    hifi: float | None
    volt_hi: float | None
    volt_lo: float | None


@dataclass(frozen=True, slots=True)
class Categorical:
    serial: str
    ts_ms: int
    name: str
    value: float


def to_ms(when: datetime) -> int:
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return round(when.timestamp() * 1000)


def parse_time(value: Any) -> int | None:
    """Epoch ms from a datetime, a MessagePack timestamp, or an ISO string.

    Handles .NET's 7-digit fractional seconds and a trailing ``Z``.
    """
    if isinstance(value, datetime):
        return to_ms(value)
    if isinstance(value, msgpack.Timestamp):
        return value.to_unix_nano() // 1_000_000
    if isinstance(value, str):
        text = value.strip().replace("Z", "+00:00")
        if "." in text:
            head, rest = text.split(".", 1)
            digits = len(rest) - len(rest.lstrip("0123456789"))
            text = f"{head}.{rest[:digits][:6].ljust(6, '0')}{rest[digits:]}"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.year < 1970:  # .NET's 0001-01-01 placeholder, etc.
            return None
        try:
            return to_ms(parsed)
        except (OSError, OverflowError, ValueError):
            return None
    return None


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _map(arg: Any) -> dict[str, Any]:
    if isinstance(arg, (bytes, bytearray)):
        try:
            arg = msgpack.unpackb(bytes(arg), raw=False, timestamp=3, strict_map_key=False)
        except Exception:  # noqa: BLE001 - msgpack raises several types
            raise Discarded("combo blob not MessagePack") from None
    if isinstance(arg, dict) and isinstance(arg.get("msgpack"), dict):
        arg = arg["msgpack"]
    if not isinstance(arg, dict):
        raise Discarded("combo payload not a map")
    return arg


def combo(serial: str, args: list[Any]) -> Combo:
    if not args:
        raise Discarded("combo without arguments")
    m = _map(args[0])
    ts = parse_time(m.get("DataTimeUtc"))
    if ts is None:
        raise Discarded("combo without a time")
    voltage = number(m.get("Voltage"))
    if voltage is None or not 0 < voltage <= 400:
        raise Discarded("combo voltage missing or out of range")
    return Combo(serial, ts, voltage, number(m.get("AveragePeaksMax")),
                 number(m.get("VoltageHi")), number(m.get("VoltageLo")))


def categorical(serial: str, args: list[Any]) -> list[Categorical]:
    if not args or not isinstance(args[0], list):
        raise Discarded("categorical payload not a list")
    out: list[Categorical] = []
    for rec in args[0]:
        if not isinstance(rec, dict) or rec.get("Category") not in CATEGORIES:
            continue
        ts = parse_time(rec.get("ObsTime"))
        value = number(rec.get("Value"))
        if ts is None or value is None:
            continue
        if rec["Category"] == "frequency" and not 40 <= value <= 70:
            continue
        if rec["Category"] != "frequency" and not 0 <= value <= 1:
            continue
        out.append(Categorical(serial, ts, rec["Category"], value))
    return out


def readings(serial: str, target: str, args: list[Any]) -> list[Combo | Categorical]:
    """Readings in one invocation (empty for targets we don't use). Raises Discarded."""
    if target == COMBO_TARGET:
        return [combo(serial, args)]
    if target == CATEGORICAL_TARGET:
        return list(categorical(serial, args))
    return []
