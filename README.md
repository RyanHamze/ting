# Ting

A Home Assistant custom integration for **Whisker Labs Ting** electrical-fire /
power-quality sensors.

> ⚠️ **Unofficial.** Not affiliated with or endorsed by Whisker Labs. It talks
> to Ting's undocumented cloud API, which can change at any time. **Keep the
> official Ting app and its notifications enabled** — do not rely on this as
> your only fire-hazard alert.

## Status

🚧 **Early development.** This repo currently contains the project foundation
and the documented protocol. Functionality is being added incrementally (see
[ROADMAP.md](ROADMAP.md)) and tested before the integration is wired into Home
Assistant.

## What it will do

- Real-time **voltage** (and high/low, Hi-Fi peaks) from the Ting live stream
- **Hazard status** (electrical fire / utility power-quality / learning)
- **Power outage / sag / swell** and weather alerts from notification history
- Outdoor temperature and outage-risk conditions
- Multiple Ting devices / sites per account

## How it works

Authentication is AWS Cognito (SRP — the password is never sent). Device and
hazard data come from the `api.wskr.io` REST API; live voltage comes over a
SignalR (MessagePack) websocket. Full notes in [PROTOCOL.md](PROTOCOL.md).

## Credits

Built by studying the existing MIT-licensed community integrations — see
[CREDITS.md](CREDITS.md). Thanks to all of those authors.

## License

[MIT](LICENSE).
