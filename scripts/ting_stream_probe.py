#!/usr/bin/env python3
"""Confirm the live voltage stream works end to end, locally.

Signs in, finds your sensor's serial, connects to the SignalR hub, subscribes,
and prints a handful of real readings (voltage, frequency, THD), then stops.
This exercises signalr.py and decode.py against your actual sensor.

    pip install aiohttp msgpack
    python scripts/ting_stream_probe.py            # ~8 readings, then exit
    python scripts/ting_stream_probe.py --count 20 --seconds 60

Readings (voltage/frequency) are not personal data. The serial is shown masked.
It never sends UnInitializeStreaming, so it will not disturb the Ting app's own
live view.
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
try:
    import msgpack  # noqa: F401
except ImportError:
    sys.exit("msgpack is required: pip install msgpack")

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

from ting import decode, signalr  # noqa: E402
from ting.auth.cognito import CognitoClient, CognitoError  # noqa: E402

API_BASE = "https://api.wskr.io"
HUB = "wss://signalr.api.wskr.io/dataHub"


def _mask(serial: str) -> str:
    return f"…{serial[-4:]}" if len(serial) > 4 else "****"


async def _serials(session, uid, token, api_key) -> list[str]:
    headers = {"Authorization": f"Bearer {token}", "x-wl-api-key": api_key,
               "Accept": "application/json", "Origin": "ionic://localhost"}
    async with session.get(f"{API_BASE}/api/v1/Users/{uid}", headers=headers,
                           timeout=aiohttp.ClientTimeout(total=30)) as resp:
        body = await resp.json(content_type=None)
    out = []
    for dev in (body.get("devices") or []) if isinstance(body, dict) else []:
        if dev.get("serialNumber"):
            out.append(str(dev["serialNumber"]))
    return out


async def stream(session, serial, api_key, uid, count, seconds) -> int:
    ws = await asyncio.wait_for(session.ws_connect(
        HUB, headers={"Origin": "ionic://localhost", "x-wl-api-key": api_key},
        heartbeat=None, max_msg_size=4 * 1024 * 1024), 15)
    seen = 0
    pending: dict[str, asyncio.Future] = {}
    next_id = 0
    loop = asyncio.get_running_loop()

    # A background reader drains the socket immediately, so InitializeStreaming's
    # completion (and the data frames) are read while invoke() awaits them.
    async def reader() -> None:
        nonlocal seen
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.BINARY:
                for frame in signalr.decode(msg.data):
                    if frame.kind == signalr.COMPLETION and frame.invocation_id in pending:
                        f = pending[frame.invocation_id]
                        if not f.done():
                            f.set_result(frame.error)
                    elif frame.kind == signalr.CLOSE:
                        return
                    elif frame.kind == signalr.INVOCATION and frame.target:
                        if frame.target in decode.IGNORED_TARGETS:
                            continue
                        try:
                            found = decode.readings(serial, frame.target, frame.args or [])
                        except decode.Discarded as e:
                            print(f"    discarded: {e}")
                            continue
                        for r in found:
                            if isinstance(r, decode.Combo):
                                seen += 1
                                print(f"    voltage={r.voltage:.1f} V  "
                                      f"hi={r.volt_hi}  lo={r.volt_lo}  hifi={r.hifi}  "
                                      f"t={r.ts_ms}")
                            elif isinstance(r, decode.Categorical):
                                print(f"    {r.name}={r.value}")
            elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE,
                              aiohttp.WSMsgType.CLOSED):
                return

    async def invoke(element: str):
        nonlocal next_id
        next_id += 1
        inv = str(next_id)
        fut = loop.create_future()
        pending[inv] = fut
        args = [{"StationId": serial, "DataElement": element}, api_key, uid]
        await ws.send_bytes(signalr.invocation(inv, "InitializeStreaming", args))
        try:
            return await asyncio.wait_for(fut, 10)
        finally:
            pending.pop(inv, None)

    async def pinger():
        while not ws.closed:
            await asyncio.sleep(5)
            if not ws.closed:
                await ws.send_bytes(signalr.ping())

    def _fail_pending(_task) -> None:
        for f in pending.values():
            if not f.done():
                f.set_exception(ConnectionError("connection closed"))

    reader_task = ping_task = None
    try:
        await ws.send_bytes(signalr.HANDSHAKE)
        reply = await ws.receive(timeout=10)
        signalr.parse_handshake(reply.data)
        print(f"  [{_mask(serial)}] handshake OK; subscribing…")

        reader_task = asyncio.create_task(reader())
        reader_task.add_done_callback(_fail_pending)
        ping_task = asyncio.create_task(pinger())

        err = await invoke(decode.COMBO_ELEMENT)
        if err is not None:
            print(f"  [{_mask(serial)}] subscription refused: {err}")
            return 0
        for element in decode.CATEGORIES:
            try:
                await invoke(element)
            except (TimeoutError, asyncio.TimeoutError):
                pass
        print(f"  [{_mask(serial)}] subscribed; waiting for readings…\n")

        deadline = loop.time() + seconds
        while seen < count and loop.time() < deadline and not reader_task.done():
            await asyncio.sleep(0.25)
    finally:
        for task in (ping_task, reader_task):
            if task is not None:
                task.cancel()
        await asyncio.gather(
            *(t for t in (ping_task, reader_task) if t is not None),
            return_exceptions=True)
        if not ws.closed:
            await ws.close()
    return seen


async def main() -> int:
    ap = argparse.ArgumentParser(description="Probe the Ting live voltage stream.")
    ap.add_argument("--count", type=int, default=8, help="readings to collect before stopping")
    ap.add_argument("--seconds", type=float, default=45, help="give up after this long")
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
        serials = await _serials(session, identity.user_id, identity.access_token, identity.api_key)
        if not serials:
            print("No sensors found on the account.", file=sys.stderr)
            return 1
        print(f"\n✅ Signed in; {len(serials)} sensor(s).")
        total = 0
        for serial in serials:
            print(f"\nStreaming {_mask(serial)} …")
            try:
                total += await stream(session, serial, identity.api_key,
                                      identity.user_id, args.count, args.seconds)
            except (TimeoutError, asyncio.TimeoutError):
                print(f"  [{_mask(serial)}] timed out waiting for data "
                      "(sensor may be offline or the house has no power).")
            except Exception as err:  # noqa: BLE001
                print(f"  [{_mask(serial)}] error: {type(err).__name__}: {err}")

    if total:
        print(f"\n✅ Live stream works — decoded {total} reading(s). "
              "signalr.py + decode.py are good.")
        return 0
    print("\n⚠️ Connected but decoded no readings. Paste the output above.")
    return 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
