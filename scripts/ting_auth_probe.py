#!/usr/bin/env python3
"""Confirm Ting (Whisker Labs) sign-in works, locally and safely.

Run this on your OWN machine. It signs in to your Ting account with Cognito SRP
and prints whether it got your user id / api key. Your password is typed at a
hidden prompt (or read from the TING_EMAIL / TING_PASSWORD environment
variables); it is never stored, never printed, and never sent anywhere but
Cognito.

    pip install aiohttp
    python scripts/ting_auth_probe.py            # prompts for email + password
    python scripts/ting_auth_probe.py --show      # also prints the api key in full

Secrets are masked by default. A refused password can lock your Ting app
account, so don't run this in a tight loop.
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
    import aiohttp  # noqa: F401
except ImportError:
    sys.exit("aiohttp is required: pip install aiohttp")

# Load ONLY the auth modules, without running the package __init__.py files
# (the real ones import Home Assistant, which isn't installed here). We register
# lightweight stand-in packages so the modules' relative imports still resolve.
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


def _mask(value: str | None, show: bool) -> str:
    if not value:
        return "(none)"
    if show:
        return value
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}…{value[-4:]} ({len(value)} chars)"


async def main() -> int:
    parser = argparse.ArgumentParser(description="Probe Ting Cognito sign-in.")
    parser.add_argument("--show", action="store_true",
                        help="print the api key and tokens in full (careful)")
    args = parser.parse_args()

    email = os.environ.get("TING_EMAIL") or input("Ting email: ").strip()
    password = os.environ.get("TING_PASSWORD") or getpass.getpass("Ting password: ")
    if not email or not password:
        return _fail("email and password are both required")

    async with aiohttp.ClientSession() as session:
        client = CognitoClient(session)
        try:
            identity = await client.sign_in(email, password)
        except CognitoError as err:
            hint = " (will not retry automatically — could lock your app account)" if err.hold else ""
            return _fail(f"sign-in failed [{err.code}]: {err}{hint}")

    print("\n✅ Signed in.")
    print(f"  user_id        : {identity.user_id}")
    print(f"  api_key        : {_mask(identity.api_key, args.show)}")
    print(f"  access_token   : {_mask(identity.access_token, args.show)}")
    print(f"  refresh_token  : {_mask(identity.refresh_token, args.show)}")

    if identity.refresh_token:
        print("\nTesting token refresh…")
        async with aiohttp.ClientSession() as session:
            try:
                renewed = await CognitoClient(session).refresh(identity.refresh_token)
                ok = renewed.access_token != identity.access_token
                print(f"  refresh        : {'✅ new access token' if ok else '⚠️ same token returned'}")
            except CognitoError as err:
                print(f"  refresh        : ⚠️ failed [{err.code}]: {err}")

    print("\nAuth works. Next: the REST API (devices, hazards, notifications).")
    return 0


def _fail(message: str) -> int:
    print(f"\n❌ {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
