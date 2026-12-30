"""Client half of AWS Cognito's SRP-6a (Secure Remote Password).

SRP lets us prove we know the password without ever sending it. This is the
standard Cognito USER_SRP_AUTH scheme; the math here is the well-known SRP-6a
construction as Cognito implements it.

Adapted from the MIT-licensed community references (see CREDITS.md), chiefly
sstangle73/ting-recorder and the SRP code in the ha-whisker-ting lineage.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime

# RFC 5054, 3072-bit group with generator g = 2 — the group Cognito uses.
_N_HEX = (
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B2251"
    "4A08798E3404DDEF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C"
    "42E9A637ED6B0BFF5CB6F406B7EDEE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007C"
    "B8A163BF0598DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB9ED52907"
    "7096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3BE39E772C180E86039B2783A2EC"
    "07A28FB5C55DF06F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA051015728E5A8AAA"
    "C42DAD33170D04507A33A85521ABDF1CBA64ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4"
    "C7ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A0864D87602733EC86A64"
    "521F2B18177B200CBBE117577A615D6C770988C0BAD946E208E24FA074E5AB3143DB5BFCE0FD108E4B"
    "82D120A93AD2CAFFFFFFFFFFFFFFFF"
)
N = int(_N_HEX, 16)
G = 2
_INFO = b"Caldera Derived Key"  # Cognito's HKDF info string

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul",
           "Aug", "Sep", "Oct", "Nov", "Dec")


class SrpError(Exception):
    """A value in the SRP exchange failed its sanity check."""


def pad_hex(value: int | str) -> str:
    """Hex the way Cognito hashes big integers.

    Even length, and a leading ``00`` when the high bit is set (so the value is
    read as unsigned / two's-complement positive).
    """
    text = value if isinstance(value, str) else format(value, "x")
    if len(text) % 2:
        text = "0" + text
    elif text[0] in "89abcdefABCDEF":
        text = "00" + text
    return text


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_hex(*parts: int | str) -> int:
    """SHA-256 of the concatenated, Cognito-padded hex of each part, as an int."""
    return int(_sha256_hex(bytes.fromhex("".join(pad_hex(p) for p in parts))), 16)


# k = H(N, g), a fixed SRP-6a parameter for this group.
_K = hash_hex(N, G)


def _hkdf16(ikm: bytes, salt: bytes) -> bytes:
    """HKDF-SHA256 down to the 16-byte key Cognito derives from the SRP secret."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, _INFO + b"\x01", hashlib.sha256).digest()[:16]


def cognito_timestamp(now: datetime | None = None) -> str:
    """'Sun Sep 7 03:04:05 UTC 2026' — English names, no leading zero on the day.

    This exact format is what Cognito expects in the PASSWORD_VERIFIER response.
    """
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return (f"{_DAYS[now.weekday()]} {_MONTHS[now.month - 1]} {now.day} "
            f"{now:%H:%M:%S} UTC {now.year}")


class Srp:
    """One SRP-6a client exchange: hold the ephemeral secret, derive the key."""

    def __init__(self, pool_id: str, a: int | None = None) -> None:
        # The pool "name" is the part after the region underscore.
        self.pool_name = pool_id.split("_", 1)[1]
        self.a = a if a is not None else secrets.randbits(1024) % N
        self.big_a = pow(G, self.a, N)
        if self.big_a % N == 0:  # astronomically unlikely
            raise SrpError("SRP A is zero mod N")

    @property
    def srp_a(self) -> str:
        """The public ephemeral A, hex, to send as SRP_A."""
        return format(self.big_a, "x")

    def session_key(self, user_id_for_srp: str, password: str,
                    salt_hex: str, srp_b_hex: str) -> bytes:
        """Derive the 16-byte session key from the challenge values."""
        big_b = int(srp_b_hex, 16)
        if big_b % N == 0:
            raise SrpError("SRP B is zero mod N")
        u = hash_hex(self.big_a, big_b)
        if u == 0:
            raise SrpError("SRP u is zero")
        inner = _sha256_hex(f"{self.pool_name}{user_id_for_srp}:{password}".encode())
        x = int(_sha256_hex(bytes.fromhex(pad_hex(salt_hex) + inner)), 16)
        s = pow(big_b - _K * pow(G, x, N), self.a + u * x, N)
        return _hkdf16(bytes.fromhex(pad_hex(s)), bytes.fromhex(pad_hex(u)))

    def signature(self, key: bytes, user_id_for_srp: str,
                  secret_block: str, timestamp: str) -> str:
        """HMAC over poolName + userId + SECRET_BLOCK + timestamp, base64."""
        msg = (self.pool_name.encode() + user_id_for_srp.encode()
               + base64.b64decode(secret_block) + timestamp.encode())
        return base64.b64encode(hmac.new(key, msg, hashlib.sha256).digest()).decode()
