# Roadmap

Functions are added and tested one at a time **before** wiring the integration
into Home Assistant. Rough order:

### Phase 1 — Auth (talk to the cloud)  ✅ code in; needs a live test run
- [x] `auth/srp.py` — Cognito SRP-6a math (A, key, signature, timestamp)
- [x] `auth/cognito.py` — InitiateAuth / RespondToAuthChallenge / GetUser / refresh
- [x] `scripts/ting_auth_probe.py` — standalone probe for sign-in + `user_id`/`api_key`
- [ ] **Live test:** run the probe with real credentials (owner does this locally)

### Phase 2 — REST data
- [ ] `api.py` — `GET Users`, `conditions`, `Notifications/history`
- [ ] Hazard-state derivation + notification parsing
- [ ] Probe script dumping devices, hazards, conditions, notifications

### Phase 3 — Live stream
- [ ] `signalr.py` — MessagePack hub framing + handshake
- [ ] `decode.py` — comboBinaryData / categorical → voltage, freq, THD
- [ ] Publish throttle (~every few seconds)

### Phase 4 — Home Assistant wiring
- [ ] `const.py`, `manifest.json` (done: skeleton)
- [ ] `coordinator.py` — merge REST poll + live stream
- [ ] `config_flow.py` — email/password sign-in
- [ ] `sensor.py` / `binary_sensor.py` / `event.py`
- [ ] `__init__.py` setup/unload, options flow
- [ ] HACS packaging, tests

### Safety / account care (throughout)
- [ ] One sign-in at a time, per-hour cap, HOLD after a refused password
- [ ] Prefer refresh token; password only when refresh is rejected
- [ ] Never log email / password / tokens
