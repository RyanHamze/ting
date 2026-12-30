# Credits & attribution

This project is built by reading the existing open-source Home Assistant
community integrations for Whisker Labs Ting. **All of them are MIT licensed**,
and this project is MIT licensed too. None of them is affiliated with or
endorsed by Whisker Labs.

Where this project reuses or adapts code, the relevant source file notes it
inline. The upstream projects, and what each contributed to our understanding:

| Repository | Author | What we learned / used |
|------------|--------|------------------------|
| [aidenmitchell/ha-whisker-ting](https://github.com/aidenmitchell/ha-whisker-ting) | Aiden Mitchell | The **original** `whisker_ting` integration; baseline entity/auth/API shape |
| [simplytoast1/ha-whisker-ting](https://github.com/simplytoast1/ha-whisker-ting) | (fork) | Entity model, `protocol.py`, event/notification model, config flow |
| [jasonjhofmann/ha-whisker-ting](https://github.com/jasonjhofmann/ha-whisker-ting) | Jason Hofmann | Consolidated fork: multi-device, alert feed, test suite |
| [Underzenith85/ha-whisker-ting](https://github.com/Underzenith85/ha-whisker-ting) | (fork) | Modular `api/`, `auth/` (SRP), `stream/` split; history import |
| [MindHome-Inc/ha-wisker-ting-repo](https://github.com/MindHome-Inc/ha-wisker-ting-repo) | MindHome Inc | Fork; blueprints |
| [drwahl/ting-hass](https://github.com/drwahl/ting-hass) | coffee-the-dev | The `ting` domain, `signalr.py`, publish throttle |
| [reedr/ting-hass](https://github.com/reedr/ting-hass) | reedr | Aggregator + event handling |
| [jrackerby/whisker-ting](https://github.com/jrackerby/whisker-ting) | Joel Rackerby | SRP implementation, flat layout |
| [sstangle73/ting-recorder](https://github.com/sstangle73/ting-recorder) | Steven Storie | **Clearest end-to-end protocol reference**: Cognito SRP, SignalR MessagePack hub, REST field mapping, payload decode |

See [PROTOCOL.md](PROTOCOL.md) for the synthesized protocol notes drawn from
these sources.

## MIT notices preserved

Each upstream repository is distributed under the MIT License. Copyright is
held by the respective authors above (notably "Copyright (c) 2024 Aiden
Mitchell" across the `whisker_ting` lineage, and the individual authors of the
`ting-hass`, `whisker-ting`, and `ting-recorder` projects). Their MIT permission
notices are honored; this project's own MIT license applies to the code written
here.
