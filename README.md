# Ting

A Home Assistant custom integration for **Whisker Labs Ting** electrical-fire /
power-quality sensors.

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Validate](https://github.com/RyanHamze/ting/actions/workflows/validate.yml/badge.svg)](https://github.com/RyanHamze/ting/actions/workflows/validate.yml)
[![GitHub release](https://img.shields.io/github/v/release/RyanHamze/ting?include_prereleases&sort=semver)](https://github.com/RyanHamze/ting/releases)
[![License: MIT](https://img.shields.io/github/license/RyanHamze/ting)](LICENSE)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=RyanHamze&repository=ting&category=integration)

> ⚠️ **Unofficial.** Not affiliated with or endorsed by Whisker Labs. It talks
> to Ting's undocumented cloud API, which can change at any time. **Keep the
> official Ting app and its notifications enabled** — do not rely on this as
> your only fire-hazard alert. See the [Disclaimer](#disclaimer).

## Disclaimer

**This is an unofficial, independent project. It is NOT the official Ting app,
and it is NOT affiliated with, authorized by, endorsed by, or sponsored by
Whisker Labs, Inc.** "Ting" and "Whisker Labs" are trademarks of their
respective owners and are used here only to describe compatibility.

This software is provided **for educational and personal use only**, **"AS IS"
and without warranty of any kind**. It relies on an undocumented cloud API that
may change or stop working at any time. To the fullest extent permitted by law,
the author accepts **no liability** for any loss, damage, injury, data loss,
account lockout, missed or incorrect alerts, or any other harm arising from the
use of (or inability to use) this software. You use it entirely **at your own
risk**. See the [LICENSE](LICENSE) and [DISCLAIMER.md](DISCLAIMER.md).

**Safety:** Ting is a fire-safety device. Do **not** treat this integration as a
safety system. Keep the official Ting app installed with notifications enabled,
and keep working smoke/fire alarms in your home.

## Status

✅ **Data layer validated against a real account.** Cognito sign-in, the REST
API (devices, hazard status, temperature, outage risk, notifications), and the
live SignalR voltage stream have all been confirmed end-to-end with the probe
scripts. Remaining: install in Home Assistant and verify the entities in a
running instance. See [ROADMAP.md](ROADMAP.md).

## What it does

- Real-time **voltage** (and high/low, Hi-Fi peaks) from the Ting live stream
- **Hazard status** (electrical fire / utility power-quality / learning)
- **Power outage / sag / swell** and weather alerts from notification history
- Outdoor temperature and outage-risk conditions
- Multiple Ting devices / sites per account
- A ready-made **dashboard** and notification **blueprints** (see `dashboards/`
  and `blueprints/`)

## Install (HACS custom repository)

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/RyanHamze/ting`
   as an **Integration**.
2. Install **Ting (Whisker Labs)**, then restart Home Assistant.
3. **Settings → Devices & services → Add integration → Ting**, and sign in with
   your Ting app email and password.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ting)

Or copy `custom_components/ting/` into your HA `config/custom_components/` folder
and restart.

## Dashboard

An example dashboard is in [`dashboards/ting-dashboard.yaml`](dashboards/ting-dashboard.yaml):
gauges, live voltage/frequency graphs, raw readings, long-term history and
alerts. It is a **standalone example you copy in** — the integration never
creates or overrides any of your dashboards (including the built-in Energy
dashboard). Paste the cards into a new dashboard, or into any existing one, and
replace the entity IDs with your own (Home Assistant names them from your device
and site, so yours will differ).

## Can I control the Ting from Home Assistant?

No — this is a **read-only** integration, like every other community Ting
project. Ting's cloud exposes status only; there is no known API to toggle
**learning mode** (it is automatic — the sensor re-baselines itself after power
events) or to change device settings. Account notification preferences still
live in the official Ting app. What you *can* do is react to Ting in HA with
automations (notify, TTS, turn on a light on a hazard) — see the
[`blueprints/`](blueprints/).

## Test auth first (recommended)

Before installing, confirm sign-in works with the local probe — it never sends
your password anywhere but Cognito:

```bash
pip install aiohttp
python scripts/ting_auth_probe.py
```

> ⚠️ Too many failed sign-ins can lock your Ting app account. Don't run the
> probe (or retry setup) in a loop with a wrong password.

To avoid re-typing credentials when running the probes repeatedly, set them for
the current terminal session only (PowerShell) — they clear when you close it
and are never saved to disk or history:

```powershell
.\scripts\ting_env.ps1
```

The probes also read `TING_EMAIL` / `TING_PASSWORD` if you prefer to set those
yourself.

## How it works

Authentication is AWS Cognito (SRP — the password is never sent). Device and
hazard data come from the `api.wskr.io` REST API; live voltage comes over a
SignalR (MessagePack) websocket. Full notes in [PROTOCOL.md](PROTOCOL.md).

## Credits

Built by studying the existing MIT-licensed community integrations — see
[CREDITS.md](CREDITS.md). Thanks to all of those authors.

## License

[MIT](LICENSE).
