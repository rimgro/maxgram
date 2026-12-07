# Prior art decision

Date: 2026-12-07

## Decision

Use [`mochensky/aiomaxuser`](https://github.com/mochensky/aiomaxuser) as the MAX engine. Do not reverse the protocol ourselves.

Reasons:

- It targets the current binary web protocol (MessagePack + LZ4), while older WebSocket-JSON projects are dead (`ws-api.oneme.ru` no longer responds).
- It covers everything v1 needs: token auth, chat list, history, send, edit/delete, media, reactions, and live events.
- It is MIT, typed, and published on PyPI (`aiomaxuser==1.0.0`).
- It auto-updates the MAX web version, which reduces breakage.

## Calls

[`weristvlad/max-fuck`](https://github.com/weristvlad/max-fuck) is the best available calls reference: full opcode table, APK notes, and a working WebRTC implementation via `aiortc`. It targets an older protocol build (26.11.0), so it is a reference and an optional daemon backend, not the primary dependency.

Calls will run in the daemon (desktop/VPS), never inside the Android plugin: `aiortc` is a native dependency and cannot be shipped reliably in the plugin runtime.

## Rejected / not chosen

- `unosmm/max-messenger-mobile-api-unofficial` — README only, no code.
- `arsrus721/maxclientapi` / `-go` — old JSON WebSocket protocol, superseded.
- `MaxApiTeam/PyMax` — capable and active, but heavier (Pydantic, larger surface) and still no calls. Keep as a fallback if `aiomaxuser` breaks.

## Architecture consequence

Because `lz4`/`msgpack` are native, the engine runs in a daemon (`maxgramd`), not in the exteraGram plugin. The plugin is a thin HTTP/WebSocket client. This also keeps the MAX session alive when the Android app is backgrounded.
