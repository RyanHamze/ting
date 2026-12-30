#!/usr/bin/env python3
"""Dump the Ting REST responses, with personal data redacted, to align parsing.

Signs in, calls the three REST endpoints, and prints each response as a tree of
**field names** with safe sample values. Anything that could identify you — the
account, device serials, names, address, location, tokens — is replaced with a
``<redacted:type>`` marker, so the output is safe to share. Non-sensitive
scalars (voltages, hazard statuses, flags, small numbers) are shown so the field
meanings are clear.

    pip install aiohttp
    python scripts/ting_rest_probe.py            # redacted (safe to paste)
    python scripts/ting_rest_probe.py --raw       # full values (do NOT share)
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
import types
from pathlib import Path

try:
    import aiohttp
except ImportError:
    sys.exit("aiohttp is required: pip install aiohttp")

# Windows consoles often default to cp1252 and choke on ✅/⚠️; force UTF-8.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

_ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "ting"
for _name, _path in (("ting", _ROOT), ("ting.auth", _ROOT / "auth")):
    _pkg = types.ModuleType(_name)
    _pkg.__path__ = [str(_path)]
    sys.modules[_name] = _pkg

from ting.auth.cognito import CognitoClient, CognitoError  # noqa: E402

API_BASE = "https://api.wskr.io"
ENDPOINTS = {
    "user": "/api/v1/Users/{uid}",
    "conditions": "/api/v1/Users/{uid}/conditions",
    "notifications": "/api/v1/Notifications/history/{uid}",
}

# Values under these key names are hidden (case-insensitive substring match).
SENSITIVE = (
    "token", "secret", "apikey", "api_key", "x-wl", "password", "auth",
    "email", "phone", "mobile", "address", "street", "city", "state", "zip",
    "postal", "country", "lat", "lon", "lng", "latitude", "longitude", "geo",
    "name", "serial", "stationid", "station_id", "deviceid", "device_id",
    "userid", "user_id", "guid", "uuid", "mac", "ssid", "ip", "account",
    "firstname", "lastname", "owner", "contact", "customer", "site",
)


def _sensitive(key: str) -> bool:
    k = key.lower()
    return any(s in k for s in SENSITIVE)


def redact(value, key: str = "", raw: bool = False, depth: int = 0):
    pad = "  " * depth
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = []
        for k, v in value.items():
            shown = redact(v, k, raw, depth + 1)
            lines.append(f"{pad}  {k}: {shown}")
        return "\n" + "\n".join(lines)
    if isinstance(value, list):
        if not value:
            return "[] (empty)"
        # Show the first element's shape plus the count.
        head = redact(value[0], key, raw, depth + 1)
        more = f"   … +{len(value) - 1} more" if len(value) > 1 else ""
        return f"[{len(value)}]{more}{head if head.startswith(chr(10)) else ' ' + head}"
    # scalar
    if not raw and _sensitive(key):
        return f"<redacted:{type(value).__name__}>"
    if isinstance(value, str):
        if not raw and len(value) > 48:
            return f"<str len={len(value)}>"
        return repr(value)
    return repr(value)


async def fetch(session, path, token, api_key):
    headers = {
        "Authorization": f"Bearer {token}",
        "x-wl-api-key": api_key,
        "Accept": "application/json",
        "Origin": "ionic://localhost",
    }
    async with session.get(API_BASE + path, headers=headers,
                           timeout=aiohttp.ClientTimeout(total=30)) as resp:
        try:
            body = await resp.json(content_type=None)
        except Exception:  # noqa: BLE001
            body = (await resp.text())[:200]
        return resp.status, body


async def main() -> int:
    ap = argparse.ArgumentParser(description="Dump Ting REST responses (redacted).")
    ap.add_argument("--raw", action="store_true", help="show full values (do NOT share)")
    args = ap.parse_args()

    email = os.environ.get("TING_EMAIL") or input("Ting email: ").strip()
    password = os.environ.get("TING_PASSWORD") or getpass.getpass("Ting password: ")
    if not email or not password:
        print("email and password required", file=sys.stderr)
        return 1

    async with aiohttp.ClientSession() as session:
        try:
            identity = await CognitoClient(session).sign_in(email, password)
        except CognitoError as err:
            print(f"\n❌ sign-in failed [{err.code}]: {err}", file=sys.stderr)
            return 1
        print(f"\n✅ Signed in (api key {'present' if identity.api_key else 'missing'}).")
        for label, template in ENDPOINTS.items():
            path = template.format(uid=identity.user_id)
            print(f"\n{'=' * 60}\n{label}: GET {template}")
            try:
                status, body = await fetch(session, path, identity.access_token, identity.api_key)
            except Exception as err:  # noqa: BLE001
                print(f"  request error: {type(err).__name__}: {err}")
                continue
            print(f"  HTTP {status}")
            print(redact(body, raw=args.raw))

    if not args.raw:
        print(f"\n{'=' * 60}\nRedacted — safe to paste back. Field names are shown; "
              "sensitive values are masked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
