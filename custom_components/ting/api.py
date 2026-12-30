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
_SERIAL_KEYS = ("serialNumber", "serial", "stationId", "StationId", "deviceId")
_NAME_KEYS = ("name", "label", "friendlyName", "nickname", "siteName")
_FW_KEYS = ("version", "firmwareVersion", "firmware", "fwVersion")
_HEALTHY = ("no_hazards", "ok", "normal", "none", "nohazards", "no hazards detected")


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


def _status_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    return text or None


def _by_site(mapping: Any, site_id: str) -> float | None:
    """Look up a site-keyed value (JSON keys are strings; ids may be ints)."""
    if not isinstance(mapping, dict):
        return None
    for key in (site_id, str(site_id)):
        if key in mapping:
            return number(mapping[key])
    try:
        return number(mapping[int(site_id)])
    except (ValueError, TypeError, KeyError):
        return None


def hazard_from(device: dict[str, Any], *, power_quality: bool = False) -> HazardStatus:
    """Derive hazard state from a device record's ``fireHazardStatus`` block.

    Real shape (see PROTOCOL.md):
      device.isFire (bool)
      device.fireHazardStatus = {learningMode, message,
          efhStatus: {status, level, message}, ufhStatus: {status, level}}
    ``status`` is null when healthy; ``message`` reads "No Hazards Detected".
    """
    fhs = device.get("fireHazardStatus")
    fhs = fhs if isinstance(fhs, dict) else {}
    efh = fhs.get("efhStatus") if isinstance(fhs.get("efhStatus"), dict) else {}
    ufh = fhs.get("ufhStatus") if isinstance(fhs.get("ufhStatus"), dict) else {}

    efh_s = _status_str(efh.get("status"))
    ufh_s = _status_str(ufh.get("status"))
    learning = bool(fhs.get("learningMode") or device.get("learningMode"))
    message = fhs.get("message") or efh.get("message")
    is_fire = bool(device.get("isFire")) or any(
        s and "fire" in s and "not" not in s for s in (efh_s, ufh_s))
    had_block = bool(fhs) or "isFire" in device

    if is_fire:
        overall = "fire_hazard"
    elif power_quality:
        overall = "power_quality_hazard"
    elif any(s and ("elevated" in s or "suspicious" in s or "warn" in s) for s in (efh_s, ufh_s)):
        overall = "elevated_suspicious"
    elif any(s and ("not_fire" in s or "notfire" in s or "reviewed" in s) for s in (efh_s, ufh_s)):
        overall = "reviewed_not_fire"
    elif learning:
        overall = "learning"
    elif had_block:
        # A block is present, no active status -> healthy.
        overall = "no_hazards"
    else:
        overall = "unknown"

    return HazardStatus(
        overall=overall, efh_status=efh_s, ufh_status=ufh_s,
        efh_level=number(efh.get("level")), ufh_level=number(ufh.get("level")),
        learning_mode=learning, is_fire=is_fire, power_quality=power_quality,
        message=(str(message) if message else None),
    )


def notification_from(record: dict[str, Any]) -> TingNotification | None:
    # eventTimestampUtc is often a bogus 0001-01-01; prefer the local event
    # time, then the sent time. parse_time rejects the year-1 placeholder.
    ts = parse_time(_first(record, (
        "eventTimestampLocal", "sentUtc", "timestamp", "createdAt", "eventTime")))
    if ts is None or ts <= 0:
        return None
    nid = str(_first(record, ("id", "notificationId", "guid", "uuid")) or ts)
    event = str(_first(record, ("eventType", "type", "notificationType")) or "unknown")
    category = _first(record, ("eventCategory", "category"))
    serial = _first(record, _SERIAL_KEYS)
    return TingNotification(
        id=nid, serial=(str(serial) if serial else None),
        ts_ms=ts, event_type=event,
        category=(str(category) if category else None),
        title=(str(_first(record, ("title", "subject", "heading"))) or None),
        message=(str(_first(record, ("message", "body", "text", "description", "subtitle"))) or None),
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
        """Map of serial -> DeviceState from the user record + conditions.

        Hazard comes from each device's ``fireHazardStatus`` plus the site's
        ``isPowerQualityHazard``; temperature and outage risk come from
        ``conditions`` keyed by site id.
        """
        states: dict[str, DeviceState] = {}
        user = await self._get(API_USER.format(user_id=user_id), token, api_key)

        # Site id -> power-quality flag (sites appear only on the user record).
        site_pq: dict[str, bool] = {}
        for site in _as_list(user.get("sites"), "sites"):
            if (sid := site.get("id")) is not None:
                site_pq[str(sid)] = bool(site.get("isPowerQualityHazard"))

        for rec in _as_list(user, "devices", "sensors", "stations"):
            serial = _first(rec, _SERIAL_KEYS)
            if serial is None:
                continue
            serial = str(serial)
            sid = rec.get("siteId") or rec.get("locationId")
            site_id = str(sid) if sid is not None else None
            states[serial] = DeviceState(
                serial=serial,
                name=(str(_first(rec, _NAME_KEYS)) if _first(rec, _NAME_KEYS) else None),
                firmware=(str(_first(rec, _FW_KEYS)) if _first(rec, _FW_KEYS) else None),
                site_id=site_id,
                hazard=hazard_from(rec, power_quality=site_pq.get(site_id or "", False)),
                frozen_pipe=(bool(rec.get("hasFrozenPipe")) if "hasFrozenPipe" in rec else None),
            )

        try:
            conditions = await self._get(API_CONDITIONS.format(user_id=user_id), token, api_key)
        except TingApiError as err:
            if err.auth:
                raise
            log.debug("conditions unavailable: %s", err)
            conditions = {}

        temps = conditions.get("currentTemperatures") if isinstance(conditions, dict) else None
        risks = conditions.get("currentOutageRisks") if isinstance(conditions, dict) else None

        for rec in _as_list(conditions, "devices", "sensors"):
            serial = _first(rec, _SERIAL_KEYS)
            if serial is None:
                continue
            state = states.setdefault(str(serial), DeviceState(serial=str(serial)))
            sid = rec.get("siteId") or rec.get("locationId")
            if sid is not None:
                state.site_id = str(sid)
            state.hazard = hazard_from(rec, power_quality=site_pq.get(state.site_id or "", False))
            if "hasFrozenPipe" in rec:
                state.frozen_pipe = bool(rec.get("hasFrozenPipe"))

        # Temperature / outage risk are keyed by site id.
        for state in states.values():
            if state.site_id:
                state.outdoor_c = _by_site(temps, state.site_id)
                state.outage_risk = _by_site(risks, state.site_id)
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
