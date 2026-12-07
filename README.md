# maxgram

Bridge **MAX** (max.ru, VK) into **exteraGram** / **AyuGram**: MAX chats inside the Telegram client, marked with a MAX badge, two-way text messaging, and — if the protocol allows — calls.

## Idea

- exteraGram has a Python plugin SDK (`BasePlugin`, SDK 1.4.4.3). AyuGram's full build is a fork of exteraGram with the same plugin support.
- MAX has no public user API. The official Bot API (`platform-api.max.ru`) is bot-only and cannot act as a user.
- We reverse the MAX clients ourselves:
  - `web.max.ru` — SvelteKit web client, JS bundles are fetchable and reference the HTTP/WebSocket backend.
  - `ru.oneme.app` — Android APK; binary protocol to `api.oneme.ru` (harder, useful for calls and media).
- Prior art to reuse or borrow from: `unosmm/max-messenger-mobile-api-unofficial`, `mochensky/max-user-api`, `arsrus721/maxclientapi`, `arsrus721/maxclientapi-go`. None of them integrates with a Telegram client.

## Architecture (proposed)

1. **Protocol research harness** — mitmproxy addon + web bundle scraper; produce `docs/protocol.md` with auth flow, endpoints, WebSocket events.
2. **`maxgram` Python client** — token/session store, chat list, message history, send, live events. Minimal dependencies so it can run both on desktop and inside the plugin runtime.
3. **exteraGram plugin** — settings/auth UI, a "MAX" folder/tag with badge, chat entries, message send/receive, connection status.
4. **Calls** — stretch goal. WebRTC/media inside the plugin runtime is likely infeasible; decide after protocol research.

Design decision: the v1 plugin embeds the client on-device (no PC daemon required). A desktop bridge (AyuGram PLEngine HTTP API) is a later option.

## v1 scope

- Repo skeleton and runnable CLI: `maxgram login`, `chats`, `send`, `watch`.
- Capture tooling: mitmproxy addon for `web.max.ru` / `api.oneme.ru` and a helper to pull and grep the web JS bundles.
- Protocol notes in `docs/protocol.md`, based on real captured traffic.
- Installable exteraGram `.plugin` skeleton: settings screen, MAX account status, send/receive text.
- Tests with redacted recorded fixtures; no real credentials in the repo.

**Out of scope for v1:** calls, media, groups/channels, reactions/replies/edits, notification parity, multi-account, E2E.

## Later

Tracked as GitHub issues. Highlights: calls parity, media, groups, replies/reactions, avatars/contacts sync, badge/folder polish, multi-account, desktop bridge, packaging/CI, protocol-change watcher.

## Status

Scaffold. v1 build in progress.

## Layout

```
maxgram/            Python client + CLI
plugin/             exteraGram plugin (BasePlugin)
tools/              capture, bundle scraping, APK decompile helpers
docs/               protocol notes and architecture
tests/              fixtures and unit tests
```

## Risks

- Unofficial API: MAX can change the protocol or block accounts. Personal use, own account, no warranty.
- exteraGram plugin runtime may restrict third-party Python packages; keep the client stdlib-first and verify on-device early.
- MAX is a state-affiliated messenger; treat captured data as sensitive and never commit tokens, phone numbers, or chat contents.

## Run

Setup and usage instructions are added here as soon as the v1 CLI lands.
