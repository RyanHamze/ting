"""Keep one valid Ting identity, without ever risking the owner's app account.

The hard constraint: too many *refused-password* sign-ins can lock the Ting
account. So this manager:

  * refreshes with the refresh token first, and only falls back to a full
    password sign-in when there is no usable refresh token;
  * single-flights — many callers asking at once trigger one sign-in;
  * caps full password sign-ins (``MAX_SIGNINS_PER_WINDOW`` per
    ``SIGNIN_WINDOW``);
  * on a refused password (``CognitoError.hold``) stops and raises
    ``AuthHold`` so the integration triggers Home Assistant reauth instead of
    hammering the endpoint.

Only the refresh token is persisted (via ``on_tokens``); the password stays in
the config entry that Home Assistant already protects.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import aiohttp

from .cognito import CognitoClient, CognitoError, Identity

log = logging.getLogger(__name__)

MAX_SIGNINS_PER_WINDOW = 5
SIGNIN_WINDOW = 3600.0  # seconds


class AuthHold(Exception):
    """Authentication cannot proceed without the user (reauth needed)."""


class AuthRetry(Exception):
    """A transient auth failure; retrying later is safe."""


class IdentityManager:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        *,
        refresh_token: str | None = None,
        on_tokens: Callable[[str | None], Awaitable[None]] | None = None,
    ) -> None:
        self._client = CognitoClient(session)
        self._username = username
        self._password = password
        self._refresh_token = refresh_token
        self._on_tokens = on_tokens
        self._identity: Identity | None = None
        self._lock = asyncio.Lock()
        self._signin_times: list[float] = []
        self._held = False

    @property
    def held(self) -> bool:
        return self._held

    async def get(self, *, force: bool = False) -> Identity:
        """Return a valid identity, signing in or refreshing if needed."""
        if self._held:
            raise AuthHold("sign-in is on hold; reauthentication required")
        if self._identity is not None and not force:
            return self._identity
        async with self._lock:
            if self._identity is not None and not force:
                return self._identity
            return await self._establish()

    async def invalidate(self) -> None:
        """Drop the current access token (call after a 401)."""
        async with self._lock:
            self._identity = None

    async def _establish(self) -> Identity:
        token = self._refresh_token or (self._identity.refresh_token if self._identity else None)
        if token:
            try:
                identity = await self._client.refresh(token)
                await self._store(identity)
                return identity
            except CognitoError as err:
                if err.hold and err.code not in ("bad_reply",):
                    # Refresh token rejected -> fall through to a password sign-in.
                    log.debug("refresh rejected (%s); will sign in with password", err.code)
                elif not err.hold:
                    raise AuthRetry(f"refresh failed: {err}") from None
        return await self._sign_in()

    async def _sign_in(self) -> Identity:
        now = time.monotonic()
        self._signin_times = [t for t in self._signin_times if now - t < SIGNIN_WINDOW]
        if len(self._signin_times) >= MAX_SIGNINS_PER_WINDOW:
            wait = SIGNIN_WINDOW - (now - self._signin_times[0])
            raise AuthRetry(f"sign-in rate limit reached; wait {wait:.0f}s")
        self._signin_times.append(now)
        try:
            identity = await self._client.sign_in(self._username, self._password)
        except CognitoError as err:
            if err.hold:
                self._held = True
                raise AuthHold(f"sign-in refused [{err.code}]: {err}") from None
            raise AuthRetry(f"sign-in failed: {err}") from None
        await self._store(identity)
        return identity

    async def _store(self, identity: Identity) -> None:
        self._identity = identity
        if identity.refresh_token and identity.refresh_token != self._refresh_token:
            self._refresh_token = identity.refresh_token
            if self._on_tokens is not None:
                await self._on_tokens(identity.refresh_token)
