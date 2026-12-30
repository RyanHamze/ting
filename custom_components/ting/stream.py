"""Live voltage stream: one SignalR session per sensor, kept up with back-off.

Trimmed from the ting-recorder hub design (see CREDITS.md) for Home Assistant:
one task per serial, each decoded reading handed to ``on_reading``; a
``connected`` flag per serial drives the "stream connected" binary sensor.

It never sends UnInitializeStreaming — the hub shares one stream per sensor
across clients (the Ting phone app included), and releasing it would cut them
all off.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Callable

import aiohttp

from . import decode, signalr
from .auth.identity import AuthHold, AuthRetry, IdentityManager
from .const import SIGNALR_URL
from .models import VoltageReading

log = logging.getLogger(__name__)

CONNECT_TIMEOUT, HANDSHAKE_TIMEOUT, INVOKE_TIMEOUT = 15.0, 10.0, 10.0
PING_EVERY = 5.0
STALE = 60.0
BACKOFF_MIN, BACKOFF_MAX = 5.0, 300.0
REFUSED_WAIT = 600.0
_EXPECTED = (ConnectionError, aiohttp.ClientError, asyncio.TimeoutError,
             TimeoutError, signalr.ProtocolError, OSError)

ReadingHandler = Callable[[str, VoltageReading], None]
ConnectionHandler = Callable[[str, bool], None]


class TingStream:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        identities: IdentityManager,
        on_reading: ReadingHandler,
        on_connection: ConnectionHandler,
        *,
        url: str = SIGNALR_URL,
    ) -> None:
        self._session = session
        self._identities = identities
        self._on_reading = on_reading
        self._on_connection = on_connection
        self._url = url
        self._stop = asyncio.Event()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._connected: dict[str, bool] = {}

    def is_connected(self, serial: str) -> bool:
        return self._connected.get(serial, False)

    def set_serials(self, serials: set[str]) -> None:
        """Start a session for each new serial (idempotent)."""
        for serial in serials:
            if serial not in self._tasks or self._tasks[serial].done():
                self._tasks[serial] = asyncio.create_task(
                    self._run(serial), name=f"ting-stream-{serial}")

    async def stop(self) -> None:
        self._stop.set()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    def _mark(self, serial: str, connected: bool) -> None:
        if self._connected.get(serial) != connected:
            self._connected[serial] = connected
            self._on_connection(serial, connected)

    async def _run(self, serial: str) -> None:
        backoff = BACKOFF_MIN
        while not self._stop.is_set():
            delay = backoff * random.uniform(0.8, 1.2)
            try:
                streamed = await self._session_once(serial)
                backoff = BACKOFF_MIN if streamed else min(backoff * 2, BACKOFF_MAX)
            except AuthHold:
                log.warning("%s: stream paused — reauthentication needed", serial)
                return
            except AuthRetry as err:
                log.debug("%s: auth not ready (%s)", serial, err)
                delay = min(backoff * 2, BACKOFF_MAX)
                backoff = delay
            except _Refused:
                log.warning("%s: stream subscription refused; backing off", serial)
                await self._identities.invalidate()
                delay = REFUSED_WAIT * random.uniform(1.0, 1.2)
            except _EXPECTED as err:
                log.debug("%s: stream ended: %s", serial, err)
                backoff = min(backoff * 2, BACKOFF_MAX)
            except Exception:  # noqa: BLE001 - a bug must not kill the loop
                log.exception("%s: unexpected stream error", serial)
                backoff = min(backoff * 2, BACKOFF_MAX)
            finally:
                self._mark(serial, False)
            if self._stop.is_set():
                return
            await self._sleep(delay)

    async def _sleep(self, delay: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=delay)
        except (TimeoutError, asyncio.TimeoutError):
            pass

    async def _session_once(self, serial: str) -> bool:
        identity = await self._identities.get()
        ws = await asyncio.wait_for(
            self._session.ws_connect(
                self._url,
                headers={"Origin": "ionic://localhost", "x-wl-api-key": identity.api_key},
                heartbeat=None, max_msg_size=4 * 1024 * 1024,
            ),
            CONNECT_TIMEOUT,
        )
        streamed = False
        pending: dict[str, asyncio.Future[str | None]] = {}
        last_data = time.monotonic()
        next_id = 0

        # A background reader drains the socket from the moment it opens, so the
        # completion of InitializeStreaming (and the data that follows) is read
        # while invoke() awaits it. Without this, invoke() deadlocks: nothing
        # reads the reply until after invoke() returns.
        async def read_loop() -> None:
            nonlocal streamed, last_data
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.BINARY:
                    for frame in signalr.decode(msg.data):
                        if frame.kind == signalr.COMPLETION and frame.invocation_id in pending:
                            fut = pending[frame.invocation_id]
                            if not fut.done():
                                fut.set_result(frame.error)
                        elif frame.kind == signalr.CLOSE:
                            raise ConnectionError(f"hub closed: {frame.error or 'no reason'}")
                        elif frame.kind == signalr.INVOCATION and frame.target:
                            if self._dispatch(serial, frame.target, frame.args or []):
                                streamed = True
                                last_data = time.monotonic()
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    raise ConnectionError(f"websocket error: {ws.exception()}")
            raise ConnectionError(f"websocket closed (code {ws.close_code})")

        async def invoke(element: str) -> str | None:
            nonlocal next_id
            if reader.done():
                raise ConnectionError("reader ended before subscribe")
            next_id += 1
            inv = str(next_id)
            fut: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
            pending[inv] = fut
            args = [{"StationId": serial, "DataElement": element}, identity.api_key, identity.user_id]
            await ws.send_bytes(signalr.invocation(inv, "InitializeStreaming", args))
            try:
                return await asyncio.wait_for(fut, INVOKE_TIMEOUT)
            finally:
                pending.pop(inv, None)

        def _fail_pending(task: asyncio.Task) -> None:
            exc = None if task.cancelled() else task.exception()
            for fut in pending.values():
                if not fut.done():
                    fut.set_exception(exc or ConnectionError("reader ended"))

        reader: asyncio.Task[None] | None = None
        pinger: asyncio.Task[None] | None = None
        stopper: asyncio.Task[bool] | None = None
        try:
            await ws.send_bytes(signalr.HANDSHAKE)
            reply = await ws.receive(timeout=HANDSHAKE_TIMEOUT)
            if reply.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                raise signalr.ProtocolError(f"handshake got {reply.type.name}")
            signalr.parse_handshake(reply.data)

            reader = asyncio.create_task(read_loop())
            reader.add_done_callback(_fail_pending)
            pinger = asyncio.create_task(self._ping(ws))

            # ComboBinaryData is required; the categorical streams are optional.
            error = await invoke(decode.COMBO_ELEMENT)
            if error is not None:
                raise _Refused(error)
            for element in decode.CATEGORIES:
                try:
                    await invoke(element)
                except (TimeoutError, asyncio.TimeoutError):
                    pass
            self._mark(serial, True)

            stopper = asyncio.ensure_future(self._stop.wait())
            while True:
                if time.monotonic() - last_data > STALE:
                    raise ConnectionError("no data; stale")
                done, _ = await asyncio.wait(
                    {reader, stopper}, timeout=5, return_when=asyncio.FIRST_COMPLETED)
                if stopper in done:
                    return streamed
                if reader in done:
                    reader.result()  # re-raise whatever ended the reader
        finally:
            for task in (pinger, reader, stopper):
                if task is not None:
                    task.cancel()
            await asyncio.gather(
                *(t for t in (pinger, reader, stopper) if t is not None),
                return_exceptions=True)
            for fut in pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("connection closed"))
            if not ws.closed:
                try:
                    await asyncio.wait_for(ws.close(), 5)
                except (TimeoutError, asyncio.TimeoutError, *_EXPECTED):
                    pass
        return streamed

    def _dispatch(self, serial: str, target: str, args: list) -> bool:
        if target in decode.IGNORED_TARGETS:
            return False
        try:
            found = decode.readings(serial, target, args)
        except decode.Discarded as err:
            log.debug("%s: discarded %s: %s", serial, target, err)
            return False
        if not found:
            return False
        reading = VoltageReading()
        got = False
        for r in found:
            if isinstance(r, decode.Combo):
                reading.voltage, reading.ts_ms = r.voltage, r.ts_ms
                reading.voltage_hi, reading.voltage_lo = r.volt_hi, r.volt_lo
                reading.average_peaks_max = r.hifi
                got = True
            elif isinstance(r, decode.Categorical):
                if r.name == "frequency":
                    reading.frequency = r.value
                elif r.name == "thdAvg":
                    reading.thd = r.value
                got = True
        if got:
            self._on_reading(serial, reading)
        return got

    async def _ping(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        while not ws.closed:
            await asyncio.sleep(PING_EVERY)
            if not ws.closed:
                await ws.send_bytes(signalr.ping())


class _Refused(Exception):
    pass
