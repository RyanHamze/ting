"""The Ting REST API (api.wskr.io): devices, hazard conditions, notifications.

The shapes here are undocumented and read defensively — every field is looked
up by key with a fallback, so a changed or missing field degrades to ``None``
rather than raising. See PROTOCOL.md.
"""

from __future__ import annotations

import logging
from typing import Any

import aiohttp

from .const import (
    API_BASE_URL,
    API_CONDITIONS,
    API_NOTIFICATIONS,
    API_USER,
    REQUEST_TIMEOUT,
)
from .decode import number, parse_time
from .models import DeviceState, HazardStatus, TingNotification

log = logging.getLogger(__name__)

# Keys that may carry each value, tried in order (vendor has renamed some).
_SERIAL_KEYS = ("serialNumber", "serial", "stationId", "StationId", "id", "deviceId")
_NAME_KEYS = ("name", "label", "friendlyName", "nickname", "siteName")
_FW_KEYS = ("firmwareVersion", "firmware", "fwVersion")
_EFH_KEYS = ("efhStatus", "fireHazardStatus", "hazardStatus")
_UFH_KEYS = ("ufhStatus", "upstreamFireHazardStatus")


class TingApiError(Exception):
    """A REST call failed. ``auth`` is True when the token must be renewed."""

    def __init__(self, message: str, *, auth: bool = False, status: int | None = None) -> None:
        super().__init__(message)
        self.auth = auth
        self.status = status


def _first(data: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return None


def _as_list(payload: Any, *keys: str) -> list[dict[str, Any]]:
    """Pull a list of records out of the several envelope shapes the API uses."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                return [r for r in value if isinstance(r, dict)]
        if any(k in payload for k in _SERIAL_KEYS):
            return [payload]
    return []


def hazard_from(record: dict[str, Any]) -> HazardStatus:
    efh = _first(record, _EFH_KEYS)
    ufh = _first(record, _UFH_KEYS)
    efh_s = str(efh).strip().lower() if efh is not None else None
    ufh_s = str(ufh).strip().lower() if ufh is not None else None
    learning = bool(record.get("learningMode") or record.get("isLearning")
                    or "learning" in (efh_s or ""))
    is_fire = any("fire" in s and "not" not in s for s in (efh_s, ufh_s) if s)

    if is_fire:
        overall = "fire_hazard"
    elif any(s and "power" in s for s in (efh_s, ufh_s)):
        overall = "power_quality_hazard"
    elif any(s and ("elevated" in s or "suspicious" in s) for s in (efh_s, ufh_s)):
        overall = "elevated_suspicious"
    elif learning:
        overall = "learning"
    elif efh_s and ("not_fire" in efh_s or "reviewed" in efh_s):
        overall = "reviewed_not_fire"
    elif efh_s in ("no_hazards", "ok", "normal", "none") or ufh_s in ("no_hazards", "ok", "normal", "none"):
        overall = "no_hazards"
    else:
        overall = "no_hazards" if efh_s or ufh_s else "unknown"

    return HazardStatus(
        overall=overall, efh_status=efh_s, ufh_status=ufh_s,
        efh_level=number(record.get("efhLevel") or record.get("fireHazardLevel")),
        ufh_level=number(record.get("ufhLevel")),
        learning_mode=learning, is_fire=is_fire,
    )


def notification_from(record: dict[str, Any]) -> TingNotification | None:
    ts = parse_time(_first(record, ("timestamp", "time", "createdAt", "eventTime", "date")))
    if ts is None:
        return None
    nid = str(_first(record, ("id", "notificationId", "guid", "uuid")) or ts)
    event = str(_first(record, ("eventType", "type", "notificationType", "category")) or "unknown")
    return TingNotification(
        id=nid, serial=(str(_first(record, _SERIAL_KEYS)) if _first(record, _SERIAL_KEYS) else None),
        ts_ms=ts, event_type=event,
        category=(str(record["category"]) if record.get("category") else None),
        title=(str(_first(record, ("title", "subject", "heading"))) or None),
        message=(str(_first(record, ("message", "body", "text", "description"))) or None),
    )


class TingApi:
    """Thin REST wrapper. Callers pass a fresh token/api_key each call."""

    def __init__(self, session: aiohttp.ClientSession, *, base_url: str = API_BASE_URL) -> None:
        self._session = session
        self._base = base_url.rstrip("/")

    async def _get(self, path: str, token: str, api_key: str) -> Any:
        headers = {
            "Authorization": f"Bearer {token}",
            "x-wl-api-key": api_key,
            "Accept": "application/json",
            "Origin": "ionic://localhost",
        }
        try:
            async with self._session.get(
                self._base + path, headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as resp:
                status = resp.status
                if status in (401, 403):
                    raise TingApiError(f"GET {path}: {status}", auth=True, status=status)
                if status >= 400:
                    raise TingApiError(f"GET {path}: HTTP {status}", status=status)
                return await resp.json(content_type=None)
        except TingApiError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise TingApiError(f"GET {path}: {type(err).__name__}") from None

    async def devices(self, user_id: str, token: str, api_key: str) -> dict[str, DeviceState]:
        """Map of serial -> DeviceState from the user record + conditions."""
        states: dict[str, DeviceState] = {}
        user = await self._get(API_USER.format(user_id=user_id), token, api_key)
        for rec in _as_list(user, "devices", "sensors", "stations", "sensorList"):
            serial = _first(rec, _SERIAL_KEYS)
            if serial is None:
                continue
            serial = str(serial)
            states[serial] = DeviceState(
                serial=serial,
                name=(str(_first(rec, _NAME_KEYS)) if _first(rec, _NAME_KEYS) else None),
                firmware=(str(_first(rec, _FW_KEYS)) if _first(rec, _FW_KEYS) else None),
                site_id=(str(rec.get("siteId") or rec.get("locationId")) if rec.get("siteId") or rec.get("locationId") else None),
                hazard=hazard_from(rec),
                outdoor_c=number(rec.get("outdoorTemperatureC") or rec.get("outdoorTempC")),
                outage_risk=number(rec.get("outageRisk") or rec.get("powerOutageRisk")),
            )

        try:
            conditions = await self._get(API_CONDITIONS.format(user_id=user_id), token, api_key)
        except TingApiError as err:
            if err.auth:
                raise
            log.debug("conditions unavailable: %s", err)
            conditions = None
        for rec in _as_list(conditions, "conditions", "devices", "sensors"):
            serial = _first(rec, _SERIAL_KEYS)
            if serial is None:
                continue
            state = states.setdefault(str(serial), DeviceState(serial=str(serial)))
            state.hazard = hazard_from(rec)
            if (t := number(rec.get("outdoorTemperatureC") or rec.get("outdoorTempC"))) is not None:
                state.outdoor_c = t
            if (r := number(rec.get("outageRisk") or rec.get("powerOutageRisk"))) is not None:
                state.outage_risk = r
            if "frozenPipe" in rec or "frozenPipeRisk" in rec:
                state.frozen_pipe = bool(rec.get("frozenPipe") or rec.get("frozenPipeRisk"))
        return states

    async def notifications(self, user_id: str, token: str, api_key: str,
                            limit: int = 25) -> list[TingNotification]:
        try:
            payload = await self._get(API_NOTIFICATIONS.format(user_id=user_id), token, api_key)
        except TingApiError as err:
            if err.auth:
                raise
            log.debug("notifications unavailable: %s", err)
            return []
        out = []
        for rec in _as_list(payload, "notifications", "history", "events", "items"):
            if (n := notification_from(rec)) is not None:
                out.append(n)
        out.sort(key=lambda n: n.ts_ms, reverse=True)
        return out[:limit]
