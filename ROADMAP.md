# Roadmap

Functions are added and tested one at a time **before** wiring the integration
into Home Assistant. Rough order:

### Phase 1 — Auth (talk to the cloud)  ✅ code in; needs a live test run
- [x] `auth/srp.py` — Cognito SRP-6a math (A, key, signature, timestamp)
- [x] `auth/cognito.py` — InitiateAuth / RespondToAuthChallenge / GetUser / refresh
- [x] `scripts/ting_auth_probe.py` — standalone probe for sign-in + `user_id`/`api_key`
- [x] **Live test:** signed in against a real account ✅

### Phase 2 — REST data  ✅ code in
- [x] `api.py` — `GET Users`, `conditions`, `Notifications/history`
- [x] Hazard-state derivation + notification parsing (`api.py`, `models.py`)
- [x] Defensive parsing — every field looked up by key with fallbacks
- [x] **Live test:** confirmed against real responses; parsing aligned to the
      real schema (fireHazardStatus, site isPowerQualityHazard, site-keyed
      temperature/outage risk, hasFrozenPipe, sentUtc/eventTimestampLocal) ✅

### Phase 3 — Live stream  ✅ code in
- [x] `signalr.py` — MessagePack hub framing + handshake
- [x] `decode.py` — comboBinaryData / categorical → voltage, freq, THD
- [x] `stream.py` — one session per sensor, reconnect/back-off, never releases the shared stream
- [x] Publish throttle (`coordinator.py`, configurable)
- [x] Fixed a subscribe deadlock (concurrent socket reader) found in live testing
- [x] **Live test:** live voltage (~124 V) and frequency (~60.03 Hz) decoded ✅

### Phase 4 — Home Assistant wiring  ✅ code in
- [x] `const.py`, `manifest.json`
- [x] `coordinator.py` — merge REST poll + live stream
- [x] `config_flow.py` — email/password sign-in, reauth, options
- [x] `entity.py`, `sensor.py`, `binary_sensor.py`, `event.py`
- [x] `__init__.py` setup/unload, options reload, `diagnostics.py`
- [x] `strings.json` + `translations/en.json`, HACS packaging
- [ ] Install in Home Assistant and verify entities

### Advanced — view & align  ✅ code in
- [x] `dashboards/ting-dashboard.yaml` — ready-made Lovelace view (gauge, history, alerts)
- [x] `blueprints/automation/ting/ting_hazard_alert.yaml` — fire / power-quality push
- [x] `blueprints/automation/ting/ting_alert_notify.yaml` — any-alert push

### Safety / account care (throughout)  ✅
- [x] One sign-in at a time (single-flight lock), per-hour cap, HOLD → HA reauth after a refused password
- [x] Prefer refresh token; password only when refresh is rejected
- [x] Never log email / password / tokens; diagnostics redact all secrets

### Still to do
- [ ] Live end-to-end test in Home Assistant with a real account
- [ ] Unit tests for `srp`, `decode`, `signalr`, `api` parsing
- [ ] Tighten field names once confirmed against live API responses
