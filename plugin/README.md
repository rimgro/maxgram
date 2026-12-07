# MAXgram exteraGram plugin

Thin client for the **maxgramd** daemon. It renders MAX chats in its own
MAX-badged dialogs and sends/receives text over HTTP; it does not speak the
MAX protocol itself.

## Requirements

1. A running `maxgramd` reachable from the phone (same device via Termux,
   LAN, or a VPS).
2. The daemon URL and API key (printed by `maxgram login`, or in
   `~/.config/maxgram/config.json`).
3. exteraGram `12.5.1+` with plugin SDK `1.4.4.3+`.

## Install

```bash
# from the repo root
plugin/build.sh            # produces plugin/maxgram.plugin
```

Copy `maxgram.plugin` to the phone and install it in exteraGram
(Settings → Plugins → Install from file). Then open the plugin settings and set:

- **Daemon URL** — e.g. `http://127.0.0.1:8787` (Termux on the same phone),
  `http://192.168.1.10:8787` (LAN), or an HTTPS reverse-proxy URL.
- **API key** — the daemon key.

Use **Test connection** to check `/health`.

## Use

The drawer menu gets a **MAX** entry:

- chat list with unread counts and last-message previews
- open a chat to see history and incoming messages
- send text
- every MAX view is prefixed with the `MAX` badge

Native Telegram dialog-list injection is not part of v1; this is tracked as
later work.

## Notes

- The plugin uses only the Python stdlib (`urllib.request`, `threading`) plus
  the exteraGram SDK. `aiomaxuser` stays in the daemon.
- If the daemon is remote, terminate TLS in a reverse proxy (Caddy/nginx);
  the daemon itself speaks plain HTTP on loopback by default.
