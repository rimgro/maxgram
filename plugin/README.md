# MAXgram exteraGram plugin

Elyx plugin for **MAX** chats. The default **standalone** mode runs the
vendored pure-Python MAX engine inside the plugin — no PC, no Termux, no
daemon. **Daemon** mode talks to an optional `maxgramd` over HTTP/WS.

## Requirements

- exteraGram `12.5.1+` with Elyx support (SDK `1.4.5.3+`), Python 3.11.
- Standalone: a MAX web **token** and **device ID**.
- Daemon: a running `maxgramd` and its API key.
- No native wheels: the engine, MessagePack, and LZ4 are pure Python.

## Build

```bash
# from the repo root
./plugin/build.sh
```

This copies the repository `vendor/` tree into the artifact (it is not
committed under `plugin/`) and produces:

- `plugin/maxgram.plugin` — installable ZIP-compatible archive
- `plugin/maxgram.elyx` — the same archive with the canonical Elyx extension

Archive root contains `refmap.yml`, `metainfo.yml`, `main.py`,
`embedded_backend.py`, `daemon_client.py`, and `vendor/`.

## Install

Copy the archive to the phone and install it in exteraGram
(Settings → Plugins → Install from file). Then open the plugin settings:

- **Mode** — `Standalone` (default) or `Daemon`.
- **MAX token** / **Device ID** — standalone only.
- **Daemon URL** / **Daemon API key** — daemon only.
- **Test connection** / **Restart MAX session**.

Standalone is selected when a token and device ID are present. Without them the
plugin falls back to daemon mode, so an existing daemon setup keeps working.

## Token / device ID from web.max.ru

1. Open <https://web.max.ru>, log in, and keep the tab open.
2. DevTools → **Application** → **Local Storage** → `https://web.max.ru`.
3. Find `__oneme_auth`; its JSON value has a `token` field. Copy the token.
4. Find `__oneme_device_id`; copy the value.
5. Paste both into the plugin settings.

Logging out of that MAX browser session invalidates the token. Use a separate
browser profile and close the tab instead of logging out.

## Use

The drawer menu gets a **MAX** entry:

- chat list with unread counts and last-message previews
- open a chat to see history and incoming messages
- refresh to merge new/edited/deleted events
- send text
- every MAX view is prefixed with the `MAX` badge

Incoming messages are collected from the embedded engine's event queue while
the plugin is loaded. Native Telegram dialog-list injection is not implemented;
the MAX chat list is a separate drawer view.

## Notes

- All MAX network I/O runs in one background thread with its own asyncio loop.
  UI callbacks never perform network calls directly.
- The embedded session stops in `on_plugin_unload`; reloading the plugin
  recreates it.
- If the daemon is remote, terminate TLS in a reverse proxy (Caddy/nginx); the
  daemon itself speaks plain HTTP on loopback by default.
- Settings storage is plugin storage, not a secure vault. Do not share plugin
  backups that contain the MAX token.
