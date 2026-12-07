# maxgram

Bridge **MAX** (max.ru, VK) into **exteraGram** / **AyuGram**: MAX chats inside the Telegram client, marked with a MAX badge, two-way text messaging, and — if the ready reverse allows — calls.

## Approach: use the ready reverse

We do **not** re-reverse MAX from scratch. Working, MIT-licensed reverse-engineering projects already exist:

| Project | What it gives us | Status |
|---|---|---|
| [`mochensky/aiomaxuser`](https://github.com/mochensky/aiomaxuser) | Primary engine. Current binary web protocol (MessagePack + LZ4), auth by web session token, chats, messages, media, reactions, live events, auto-update of the MAX web version | Active, 1.0.0 on PyPI |
| [`weristvlad/max-fuck`](https://github.com/weristvlad/max-fuck) | Reference for the full opcode map, APK notes, and **WebRTC calls** via `aiortc` | Older protocol (26.11.0), still the best calls reference |
| [`MaxApiTeam/PyMax`](https://github.com/MaxApiTeam/PyMax) | Alternative engine (TCP + WS, QR login, media, sessions) | Active, heavier (Pydantic) |

`aiomaxuser` is the engine for text/messaging. `max-fuck` is the reference for calls; its `aiortc` dependency is only viable off-device.

## Architecture

`lz4` and `msgpack` are native extensions and the exteraGram plugin runtime cannot be relied on to install them. The session also dies when Android backgrounds the app. So the design is a **bridge daemon + thin plugin**:

1. **`maxgramd`** — a small daemon (desktop, VPS, or Termux) that wraps `aiomaxuser` and exposes a JSON API over HTTP + WebSocket:
   - token/device-id config, session persistence
   - `GET /chats`, `GET /chats/{id}/messages`, `POST /chats/{id}/messages`
   - `WS /events` for new/edited/deleted messages
   - API-key auth; binds `127.0.0.1` by default, TLS for remote use
2. **`maxgram` CLI** — login, list chats, send, watch, run the daemon.
3. **exteraGram plugin** — thin client to the daemon (loopback, LAN, or VPS). Settings for URL + key, MAX status, MAX chat list, send/receive, MAX badge.
4. **Calls (later)** — signalling and `aiortc` media live in the daemon (`max-fuck` as reference); the plugin only surfaces incoming/outgoing call UI.

Why this way: the plugin stays small and installable, the fragile native protocol runs where dependencies can be installed, and the same daemon works on a phone via Termux or on a VPS for real mobile use.

## v1 scope

- `maxgramd` daemon on top of `aiomaxuser`: config, chats, history, send, live events, API-key auth.
- Fake backend for tests so the whole stack runs without a MAX account.
- `maxgram` CLI: `login`, `daemon`, `chats`, `send`, `watch`.
- Installable exteraGram `.plugin`: settings (daemon URL + key), connection status, MAX chat list, send text, receive messages.
- `plugin/build.sh` producing `plugin/maxgram.plugin`.
- Tests with no network and no real credentials.
- README run instructions and an honest verified/blocked list.

**Out of scope for v1:** calls, media upload/download, groups/channels UI, reactions/replies UI, notification parity, multi-account, badge/folder polish.

## Later

Tracked as GitHub issues: calls, media, groups, replies/reactions, contacts/avatars, MAX badge/folder, multi-account, desktop bridge, packaging/CI, protocol-change watcher, APK pipeline.

## Status

v1 base works in fake mode: daemon, CLI, thin plugin, tests. Real MAX login needs your own token. Standalone mode (engine embedded in the `.plugin`, no daemon) is the next step — issue #12.

## Layout

```
maxgram/            daemon + CLI + MAX adapter
plugin/             exteraGram plugin (thin HTTP/WS client)
tools/              optional capture/debug helpers
docs/               architecture and prior-art decisions
tests/              fake backend, fixtures, unit tests
```

## Security

- The MAX web token grants full account access. Store it with `0600`, never commit it.
- The daemon binds to loopback by default and requires an API key. If exposed remotely, put it behind TLS (reverse proxy or built-in TLS).
- Unofficial API: MAX can change the protocol or block accounts. Personal use, own account, no warranty.
- MAX is a state-affiliated messenger; treat captured data as sensitive.

## Run

Requires Python 3.10+.

```bash
git clone https://github.com/rimgro/maxgram
cd maxgram
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[max,dev]"
```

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

### Real MAX account

1. Open <https://web.max.ru> and log in.
2. DevTools → **Application** → **Local Storage** → `https://web.max.ru`.
3. `__oneme_auth` → field `token`; `__oneme_device_id` → device ID.
4. `maxgram login` (paste both; writes the `0600` config).
5. `maxgram daemon` and `maxgram chats`.

The token is tied to the browser session: logging out of MAX in that browser
invalidates it. Use a separate browser profile and just close the tab.

### exteraGram plugin

```bash
./plugin/build.sh                 # produces plugin/maxgram.plugin
```

Install `plugin/maxgram.plugin` in exteraGram (Settings → Plugins → Install
from file), then set the daemon URL and API key in the plugin settings. See
`plugin/README.md`.

### Verified / blocked

- Verified: 30 offline tests, CLI ↔ fake daemon end-to-end, fresh-venv install,
  plugin compiles and packages.
- Blocked on a real account: MAX login and sending (needs your own
  token/device ID; not committed or tested here).
- Not yet: calls, media, groups, native dialog-list injection, and the
  standalone (engine-inside-plugin) mode.
