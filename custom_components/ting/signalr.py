"""The ASP.NET SignalR MessagePack hub protocol, only the parts Ting uses.

Frames are a 7-bit varint (LEB128) length prefix followed by a MessagePack
array whose first element is the message type:

    1 Invocation   [1, headers, invocationId|nil, target, args, streamIds?]
    3 Completion   [3, headers, invocationId, resultKind, result-or-error]
                   resultKind: 1 = error, 2 = void, 3 = result
    6 Ping         [6]
    7 Close        [7, error|nil, allowReconnect?]

The opening handshake is plain text terminated by 0x1E, not length-prefixed.
See PROTOCOL.md; adapted from the MIT-licensed references (see CREDITS.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import msgpack

RS = 0x1E  # record separator
HANDSHAKE = b'{"protocol":"messagepack","version":1}\x1e'

INVOCATION = 1
COMPLETION = 3
PING = 6
CLOSE = 7

_PING_FRAME: bytes | None = None


class ProtocolError(Exception):
    """A frame did not match the SignalR MessagePack protocol."""


@dataclass(frozen=True, slots=True)
class Message:
    kind: int
    invocation_id: str | None = None
    target: str | None = None
    args: list[Any] | None = None
    error: str | None = None


def _write_varint(n: int) -> bytes:
    if n < 0:
        raise ProtocolError("negative length")
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if pos >= len(data):
            raise ProtocolError("truncated length prefix")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift > 35:
            raise ProtocolError("length prefix too long")


def _frame(obj: list[Any]) -> bytes:
    body = msgpack.packb(obj, use_bin_type=True)
    return _write_varint(len(body)) + body


def invocation(invocation_id: str | None, target: str, args: list[Any]) -> bytes:
    """A non-blocking Invocation (invocation_id set means we want a Completion)."""
    return _frame([INVOCATION, {}, invocation_id, target, args])


def ping() -> bytes:
    global _PING_FRAME
    if _PING_FRAME is None:
        _PING_FRAME = _frame([PING])
    return _PING_FRAME


def parse_handshake(data: bytes | str) -> bytes:
    """Consume the handshake reply; return any bytes that follow it.

    The server answers with ``{}``+0x1E on success or ``{"error": "..."}``.
    """
    raw = data.encode() if isinstance(data, str) else bytes(data)
    end = raw.find(RS)
    if end == -1:
        raise ProtocolError("handshake reply had no terminator")
    text = raw[:end].decode("utf-8", "replace").strip()
    if text and text != "{}":
        if '"error"' in text:
            raise ProtocolError(f"handshake rejected: {text}")
    return raw[end + 1:]


def _one(obj: Any) -> Message:
    if not isinstance(obj, (list, tuple)) or not obj:
        raise ProtocolError("frame is not a non-empty array")
    kind = obj[0]
    if kind == PING:
        return Message(PING)
    if kind == CLOSE:
        error = obj[1] if len(obj) > 1 and isinstance(obj[1], str) else None
        return Message(CLOSE, error=error)
    if kind == INVOCATION:
        if len(obj) < 5:
            raise ProtocolError("invocation too short")
        inv_id = obj[2] if isinstance(obj[2], str) else None
        target = obj[3] if isinstance(obj[3], str) else None
        args = list(obj[4]) if isinstance(obj[4], (list, tuple)) else []
        return Message(INVOCATION, invocation_id=inv_id, target=target, args=args)
    if kind == COMPLETION:
        if len(obj) < 4:
            raise ProtocolError("completion too short")
        inv_id = obj[2] if isinstance(obj[2], str) else None
        result_kind = obj[3]
        error = None
        if result_kind == 1:  # error
            error = str(obj[4]) if len(obj) > 4 else "error"
        return Message(COMPLETION, invocation_id=inv_id, error=error)
    # Types we don't use (StreamItem=2, CancelInvocation=5, Ack=8, Sequence=9):
    return Message(int(kind) if isinstance(kind, int) else -1)


def decode(data: bytes) -> list[Message]:
    """Parse all length-prefixed frames in one websocket binary message."""
    out: list[Message] = []
    pos = 0
    unpacker = msgpack.Unpacker(raw=False, timestamp=3, strict_map_key=False)
    while pos < len(data):
        length, pos = _read_varint(data, pos)
        end = pos + length
        if end > len(data):
            raise ProtocolError("frame runs past the buffer")
        unpacker.feed(data[pos:end])
        try:
            obj = unpacker.unpack()
        except msgpack.OutOfData:
            raise ProtocolError("frame body is not complete MessagePack") from None
        except Exception as err:  # noqa: BLE001 - msgpack raises several types
            raise ProtocolError(f"bad MessagePack: {err}") from None
        out.append(_one(obj))
        pos = end
    return out
