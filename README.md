# maxgram

Bridge **MAX** (max.ru, VK) into **exteraGram** / **AyuGram**: MAX chats inside the Telegram client, marked with a MAX badge, two-way text messaging, and — later — calls.

**Download:** [latest release](https://github.com/rimgro/maxgram/releases/latest) — `maxgram.elyx` for exteraGram/AyuGram.

## Default: standalone, no daemon

The exteraGram plugin runs the **pure-Python** MAX engine itself. There is no
PC, VPS, Termux, or companion process to install. A small optional daemon
(`maxgramd`) remains available as a fallback and for desktop/CLI use.

```
exteraGram plugin (standalone, default)
  └── EmbeddedBackend: one background thread + asyncio loop
        └── vendored aiomaxuser (MessagePack + pure-Python LZ4)

maxgramd (optional fallback)
  └── same vendored engine, JSON API over HTTP
        └── plugin daemon client / maxgram CLI
```

`aiomaxuser` is MIT, `1.0.0`, vendored with two patches: the Python 3.12
f-string in `api/media.py` is rewritten for 3.10/3.11, and
`transport/protocol.py` uses a pure-Python LZ4 decoder with uncompressed
outgoing frames. `msgpack` is the pure-Python fallback. No native wheels are
needed anywhere.

## Why the ready reverse

We do **not** re-reverse MAX from scratch.

| Project | What it gives us | Status |
|---|---|---|
| [`mochensky/aiomaxuser`](https://github.com/mochensky/aiomaxuser) | Primary engine. Current binary web protocol (MessagePack + LZ4), token auth, chats, messages, media, reactions, live events, web-version auto-update | Vendored, patched, tested offline |
| [`weristvlad/max-fuck`](https://github.com/weristvlad/max-fuck) | Full opcode map, APK notes, **WebRTC calls** via `aiortc` | Reference for later calls |
| [`MaxApiTeam/PyMax`](https://github.com/MaxApiTeam/PyMax) | Alternative engine (TCP + WS, QR login, media, sessions) | Fallback if `aiomaxuser` breaks |

## Layout

```
maxgram/            daemon + CLI + MAX adapter (uses vendor/)
plugin/             Elyx exteraGram plugin (standalone engine + daemon client)
vendor/             patched pure-Python aiomaxuser, msgpack, LZ4 decoder
docs/               architecture and prior-art decisions
tests/              fake backend, embedded engine, archive, protocol tests
```

## Install

Requires Python 3.10+ for the daemon/CLI. The plugin runtime is Python 3.11
and needs exteraGram `12.5.1+` with Elyx support (SDK `1.4.5.3+`).

```bash
git clone https://github.com/rimgro/maxgram
cd maxgram
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

`maxgram` adds the repository `vendor/` directory to `sys.path` for a checkout
or editable install. The daemon therefore works without
`pip install aiomaxuser`.

### Fake demo (no MAX account)

```bash
maxgram daemon --fake --port 8787 &
maxgram chats
maxgram send 2 "hello from maxgram"
maxgram watch          # Ctrl+C to stop
```

The daemon prints an API key on first start. The CLI reads it from
`~/.config/maxgram/config.json` (mode `0600`); override with
`MAXGRAM_URL` / `MAXGRAM_API_KEY`.

Even in this fake demo the plugin can be used in **daemon** mode; no real MAX
account is involved.

### Real MAX account

1. Open <https://web.max.ru> and log in.
2. DevTools → **Application** → **Local Storage** → `https://web.max.ru`.
3. `__oneme_auth` → field `token`; `__oneme_device_id` → device ID.
4. Either:
   - put both into the plugin settings (**MAX token**, **Device ID**) and keep
     mode **Standalone** — this is the normal setup; or
   - run `maxgram login` (writes the `0600` config) and use **Daemon** mode.

The token is tied to the browser session: logging out of MAX in that browser
invalidates it. Use a separate browser profile and just close the tab.

### exteraGram plugin

```bash
./plugin/build.sh                 # plugin/maxgram.plugin and plugin/maxgram.elyx
```

The build copies `vendor/` into the archive (it is not committed a second time)
and produces a ZIP-compatible Elyx project with `refmap.yml` at the root.

Install `plugin/maxgram.plugin` (or `maxgram.elyx`) in exteraGram
(Settings → Plugins → Install from file), then open the plugin settings:

- **Mode** — Standalone (default) uses the embedded engine; Daemon uses a
  running `maxgramd`.
- **MAX token** / **Device ID** — required for standalone.
- **Daemon URL** / **Daemon API key** — only for daemon mode.
- **Test connection** — shows engine/daemon state.
- **Restart MAX session** — stop/start the embedded engine.

The drawer gets a **MAX** entry: chat list with unread counts and previews,
chat history, refresh, and text sending. See `plugin/README.md`.

**AyuGram:** only the **full** build has plugin support (lite does not). Recent
full builds are based on exteraGram 13.x + Elyx; install `maxgram.elyx` via
Settings → exteraGram Preferences → Plugins, and update the Python SDK if
prompted. Details in `plugin/README.md`.

## Verified / blocked

**Verified offline (55 tests, no network, no token):**

- Daemon + CLI + fake backend end-to-end.
- Vendored engine imports from `vendor/` on Python 3.10; frame round-trips and
  compressed-frame decoding (`tests/test_vendor_protocol.py`).
- `EmbeddedBackend` start/stop, chats, messages, send, new/edit/delete event
  queue, multi-threaded event delivery, clean thread shutdown.
- Plugin entry module, metadata, daemon client.
- Built archive contains `vendor/aiomaxuser`, `vendor/msgpack`,
  `vendor/maxgram_lz4.py`; no `__pycache__` or duplicate source tree.

**Needs a real token (not tested here):**

- Actual MAX login, chat list, history, send, and live events.
- Whether MAX accepts uncompressed client frames (`flags=0`). If it rejects
  them, a pure-Python LZ4 *compressor* must be added — native `lz4` will not be
  reintroduced.
- TLS/certifi behaviour inside the Android runtime.

**Later / out of scope:**

- Calls (WebRTC; likely daemon/desktop first, `max-fuck` reference).
- Media upload/download UI, groups/channels UI, reactions/replies UI.
- Native Telegram dialog-list injection: the MAX list lives in its own drawer
  view, not mixed into Telegram's dialog list.
- Notification parity, multi-account, badge/folder polish.

## Security

- The MAX web token grants full account access. Plugin settings are not a
  dedicated secret vault; prefer a separate browser profile, and never commit
  tokens, phone numbers, or captured data.
- The daemon binds to loopback by default and requires an API key. If exposed
  remotely, put it behind TLS (reverse proxy).
- Unofficial API: MAX can change the protocol or block accounts. Personal use,
  own account, no warranty.
- MAX is a state-affiliated messenger; treat captured data as sensitive.

## Later

Tracked as GitHub issues: calls, media, groups, replies/reactions,
contacts/avatars, MAX badge/folder, multi-account, desktop bridge,
packaging/CI, protocol-change watcher, APK pipeline.
