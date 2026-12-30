# Ting

A Home Assistant custom integration for **Whisker Labs Ting** electrical-fire /
power-quality sensors.

> ⚠️ **Unofficial.** Not affiliated with or endorsed by Whisker Labs. It talks
> to Ting's undocumented cloud API, which can change at any time. **Keep the
> official Ting app and its notifications enabled** — do not rely on this as
> your only fire-hazard alert.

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

Or copy `custom_components/ting/` into your HA `config/custom_components/` folder
and restart.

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
