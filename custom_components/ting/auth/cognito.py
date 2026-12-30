"""Sign in to the Ting user pool (AWS Cognito), the way the Ting app does.

Flow (USER_SRP_AUTH):
  1. InitiateAuth        -> PASSWORD_VERIFIER challenge (SALT, SRP_B, SECRET_BLOCK)
  2. RespondToAuthChallenge with the SRP signature (password never sent)
  3. GetUser             -> custom:user_id and custom:api_key

REFRESH_TOKEN_AUTH renews the access token without the password.

Errors are CognitoError with a short ``code`` and ``hold``: hold is True when
retrying could lock the owner's app account (a refused password, an MFA
challenge, an unexpected 4xx). Error messages never include the username,
password or any token.

Adapted from the MIT-licensed references (see CREDITS.md), chiefly
sstangle73/ting-recorder.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import aiohttp

from ..const import COGNITO_CLIENT_ID, COGNITO_URL, COGNITO_USER_POOL_ID
from .srp import Srp, cognito_timestamp

TIMEOUT = 15.0

# Retrying after one of these cannot lock the account; anything else HOLDs.
_TRANSIENT = frozenset({
    "TooManyRequestsException", "LimitExceededException", "InternalErrorException",
    "network", "http_5xx", "bad_reply",
})


class CognitoError(Exception):
    """A sign-in / refresh failure, with a classification code."""

    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code

    @property
    def hold(self) -> bool:
        """True when retrying risks locking the account (don't auto-retry)."""
        return self.code not in _TRANSIENT


@dataclass(frozen=True)
class Identity:
    """What the REST API and the data hub need. Tokens are hidden from repr."""

    user_id: str
    api_key: str = field(repr=False)
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)


class CognitoClient:
    """Minimal async client for the Cognito Identity Provider JSON API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        url: str = COGNITO_URL,
        pool_id: str = COGNITO_USER_POOL_ID,
        client_id: str = COGNITO_CLIENT_ID,
    ) -> None:
        self._session = session
        self._url = url
        self._pool_id = pool_id
        self._client_id = client_id

    async def _call(self, target: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/x-amz-json-1.1",
            "X-Amz-Target": f"AWSCognitoIdentityProviderService.{target}",
        }
        try:
            async with self._session.post(
                self._url, data=json.dumps(payload), headers=headers,
                timeout=aiohttp.ClientTimeout(total=TIMEOUT),
            ) as resp:
                status, raw = resp.status, await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CognitoError(f"{target}: {type(err).__name__}", "network") from None
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            code = "http_5xx" if status >= 500 else "bad_reply"
            raise CognitoError(f"{target}: HTTP {status}, not JSON", code) from None
        if status != 200:
            code = ""
            if isinstance(body, dict):
                code = str(body.get("__type", "")).rsplit("#", 1)[-1]
            if status >= 500 and code not in _TRANSIENT:
                code = "http_5xx"
            raise CognitoError(f"{target}: HTTP {status} {code or status}", code or f"http_{status}")
        if not isinstance(body, dict):
            raise CognitoError(f"{target}: reply is not an object", "bad_reply")
        return body

    async def _identity(self, access_token: str, refresh_token: str | None) -> Identity:
        user = await self._call("GetUser", {"AccessToken": access_token})
        attrs = user.get("UserAttributes")
        if not isinstance(attrs, list):
            raise CognitoError("GetUser: no attributes", "bad_reply")
        values = {a.get("Name"): a.get("Value") for a in attrs if isinstance(a, dict)}
        user_id, api_key = values.get("custom:user_id"), values.get("custom:api_key")
        if not user_id or not api_key:
            raise CognitoError("account missing custom:user_id / custom:api_key", "account")
        return Identity(str(user_id), str(api_key), access_token, refresh_token)

    async def sign_in(self, username: str, password: str,
                      now: datetime | None = None) -> Identity:
        """Full SRP sign-in. Never raises with the password in the message."""
        try:
            return await self._sign_in(username, password, now)
        except (ValueError, TypeError, KeyError, AttributeError) as err:
            # Never str(err) here: it could echo a secret.
            raise CognitoError(f"sign-in reply not understood ({type(err).__name__})",
                               "bad_reply") from None

    async def _sign_in(self, username: str, password: str,
                       now: datetime | None) -> Identity:
        srp = Srp(self._pool_id)
        init = await self._call("InitiateAuth", {
            "AuthFlow": "USER_SRP_AUTH",
            "ClientId": self._client_id,
            "AuthParameters": {"USERNAME": username, "SRP_A": srp.srp_a},
        })
        if init.get("ChallengeName") != "PASSWORD_VERIFIER":
            raise CognitoError(f"unexpected challenge {init.get('ChallengeName')!r}",
                               "challenge")
        params = init.get("ChallengeParameters") or {}
        for name in ("USER_ID_FOR_SRP", "SALT", "SRP_B", "SECRET_BLOCK"):
            if not isinstance(params.get(name), str):
                raise CognitoError(f"challenge missing {name}", "bad_reply")
        uid = params["USER_ID_FOR_SRP"]
        when = cognito_timestamp(now)
        key = srp.session_key(uid, password, params["SALT"], params["SRP_B"])
        answer = await self._call("RespondToAuthChallenge", {
            "ChallengeName": "PASSWORD_VERIFIER",
            "ClientId": self._client_id,
            "ChallengeResponses": {
                "USERNAME": params.get("USERNAME", username),
                "PASSWORD_CLAIM_SECRET_BLOCK": params["SECRET_BLOCK"],
                "PASSWORD_CLAIM_SIGNATURE": srp.signature(key, uid, params["SECRET_BLOCK"], when),
                "TIMESTAMP": when,
            },
        })
        if answer.get("ChallengeName"):
            raise CognitoError(f"unsupported challenge {answer['ChallengeName']!r} (MFA?)",
                               "challenge")
        result = answer.get("AuthenticationResult") or {}
        if not result.get("AccessToken"):
            raise CognitoError("no access token in reply", "bad_reply")
        return await self._identity(result["AccessToken"], result.get("RefreshToken"))

    async def refresh(self, refresh_token: str) -> Identity:
        """Renew the access token with the refresh token (no password)."""
        try:
            answer = await self._call("InitiateAuth", {
                "AuthFlow": "REFRESH_TOKEN_AUTH",
                "ClientId": self._client_id,
                "AuthParameters": {"REFRESH_TOKEN": refresh_token},
            })
            result = answer.get("AuthenticationResult") or {}
            if not result.get("AccessToken"):
                raise CognitoError("no access token in refresh reply", "bad_reply")
            # A refresh usually returns no new refresh token; keep the old one.
            return await self._identity(result["AccessToken"],
                                        result.get("RefreshToken") or refresh_token)
        except (ValueError, TypeError, KeyError, AttributeError) as err:
            raise CognitoError(f"refresh reply not understood ({type(err).__name__})",
                               "bad_reply") from None
