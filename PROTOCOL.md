# Ting (Whisker Labs) cloud protocol

> Whisker Labs publishes **no official API**. Everything here was learned by
> reading the open-source community integrations (see [CREDITS.md](CREDITS.md))
> and describes how the Ting phone app talks to Whisker's cloud. It is
> undocumented and can change without notice. Every field is optional; read by
> key, never by position.

## Endpoints

| Purpose   | URL                                        | Protocol |
|-----------|--------------------------------------------|----------|
| Auth      | `https://cognito-idp.us-east-1.amazonaws.com/` | AWS Cognito (SRP-6a) |
| REST API  | `https://api.wskr.io`                      | HTTPS/JSON |
| Live data | `wss://signalr.api.wskr.io/dataHub`        | ASP.NET SignalR (MessagePack) |

Public app identifiers (the Ting app's own, not secrets):

- Cognito user pool: `us-east-1_trW4gH661`
- Cognito app client: `4akjeqt9gtl8rgg1cksunipk9u`

## 1. Authentication — AWS Cognito, USER_SRP_AUTH

The password is **never sent**; SRP-6a proves knowledge of it.

1. `InitiateAuth` with `AuthFlow: USER_SRP_AUTH`, params `USERNAME`, `SRP_A`.
2. Server returns a `PASSWORD_VERIFIER` challenge (`SALT`, `SRP_B`,
   `SECRET_BLOCK`, `USER_ID_FOR_SRP`).
3. `RespondToAuthChallenge` with an HMAC signature over the `SECRET_BLOCK`,
   keyed by the derived SRP session key, plus a Cognito-format `TIMESTAMP`
   (`"Sun Sep 7 03:04:05 UTC 2026"`, English names, no leading zero on the day).
4. `GetUser` with the returned `AccessToken` → user attributes
   `custom:user_id` and `custom:api_key`. These two are all the REST API and
   the data hub need.

Renew with `AuthFlow: REFRESH_TOKEN_AUTH` (no password). The SRP group is
RFC 5054's 3072-bit group, generator 2; key derivation uses HKDF with info
string `"Caldera Derived Key"` (16-byte key).

**Account-safety note:** this is the owner's phone-app account. A burst of
refused sign-ins can lock them out of the app. Sign in once at a time, cap
attempts per hour, and on a refused password HOLD for hours rather than
retrying. Prefer the refresh token; fall back to the password only when the
refresh token is rejected.

## 2. REST API (`api.wskr.io`)

Headers: `Authorization: Bearer <access token>`, `x-wl-api-key: <api_key>`.

| Endpoint | Returns |
|----------|---------|
| `GET /api/v1/Users/{user_id}` | `devices[]`: `serialNumber`, `version` (firmware), `siteId`, `isFire`, `hasFrozenPipe`, `fireHazardStatus{efhStatus, ufhStatus, learningMode}` |
| `GET /api/v1/Users/{user_id}/conditions` | `currentTemperatures{siteId}`, `currentOutageRisks{siteId}`, and fresher copies of the hazard fields |
| `GET /api/v1/Notifications/history/{user_id}` | ~3 months of alerts |

Status handling: `401` = identity stale (renew once); `403`/`404` = account may
not use that resource (back off ~1 h, do **not** renew).

### Hazard model

`efhStatus` = electrical fire hazard (inside the house);
`ufhStatus` = utility fire hazard (grid side). Derived overall state:

| State | Meaning |
|-------|---------|
| `no_hazards` | efh & ufh normal |
| `learning` | `learningMode` true |
| `reviewed_not_fire` | efh `ReviewedNotFire` |
| `elevated_suspicious` | efh `ElevatedSuspicious` |
| `power_quality_hazard` | ufh `PowerQualityHazard` |
| `fire_hazard` | `isFire` true, or efh `PossibleFire`/`HazardFound` |
| `unknown` | anything else |

Notification `eventType` values seen: `PowerOutage`, `PowerOutageAndRestored`,
`PowerRestored`, `Sag`, `Swell`, `WeatherAlert`, `FireHazard`, `FrozenPipe`.
Use `eventTimestampLocal` for the real event time (`eventTimestampUtc` is often
a `0001-01-01` placeholder; `sentUtc` is the fallback).

## 3. Live data — SignalR hub (MessagePack)

Handshake: send `{"protocol":"messagepack","version":1}` + `0x1E`; hub replies
`{}` + `0x1E`. Then binary frames, each one or more messages of a VarInt length
followed by a MessagePack array:

- Invocation `[1, headers, invocation_id, target, arguments, stream_ids]`
- Completion `[3, headers, invocation_id, result_kind, result?]`
- Ping `[6]`, Close `[7, error?, allow_reconnect?]`

Readings arrive as Invocations (~4 Hz):

- **`updateComboBinaryData`** — `args[0]` is a map (sometimes a MessagePack
  blob of one): `Voltage` (RMS volts), `VoltageHi`/`VoltageLo` (sensor's
  long-window high/low, not per-sample), `AveragePeaksMax` (Ting "Hi-Fi"),
  `DataTimeUtc` (sample time).
- **`updateGraphMultiCategorical`** — `args[0]` is a list of
  `{Category, Value, ObsTime}`; categories `frequency` (Hz) and
  `thdMin`/`thdAvg`/`thdMax` (ratio, 0.03 = 3%), THD about every 30 s.
- `updateGraphMulti` repeats the categorical data and is ignored.

Sanity bounds used by the references: voltage `0 < v <= 400`, frequency
`40–70 Hz`, THD `0–1`.

Because the stream is ~4 Hz, throttle state writes (publish at most every few
seconds) so Home Assistant's recorder is not flooded (~345k rows/day/entity
otherwise).
