# Embedded (all-in-plugin) mode

Status: **implemented** as the default. The optional daemon remains a fallback.

## What changed

`aiomaxuser` was pure Python except two native imports:

| Import | Fix |
|---|---|
| `msgpack` | Bundle the pure-Python fallback (`msgpack/fallback.py`, Apache-2.0) |
| `lz4.block` | Bundle a pure-Python LZ4 block decoder; send uncompressed frames (`flags = 0`) |

`aiomaxuser==1.0.0` also used a Python 3.12 nested-quote f-string in
`api/media.py`; the vendored copy rewrites it for Python 3.10/3.11. The
vendored tree lives in the repository-level `vendor/` and is copied into the
plugin archive by `plugin/build.sh` (never committed twice).

## Runtime design

- `plugin/embedded_backend.py` owns one background thread with a private
  `asyncio` loop and one `aiomaxuser.Client`.
- Public thread-safe API: `start()`, `stop()`, `status()`, `chats()`,
  `messages(chat_id, limit)`, `send(chat_id, text)`.
- New/edited/deleted messages are converted on the engine thread and pushed
  into a `queue.Queue`; the plugin drains it into its local incoming buffer.
- `start()` returns immediately. Callers that need the first connection wait
  with `wait_ready()` from a worker thread. The UI thread never performs a
  network request.
- `stop()` sets an asyncio stop event, lets `Client.stop()` close the socket,
  and joins the thread; `on_plugin_unload` calls it.
- Standalone is used when a token and device ID are present. Otherwise the
  plugin falls back to daemon mode. Daemon mode keeps the old long-poll client.

## Elyx packaging

- `plugin/refmap.yml` points at `main.py` and `metainfo.yml`.
- `plugin/metainfo.yml` declares
  `requirements: "websockets>=15, httpx>=0.27, certifi"` — all pure Python.
- `plugin/build.sh` copies `vendor/` and writes `maxgram.plugin` plus
  `maxgram.elyx`.

## Verified offline

- Pure LZ4 decoder matches `python-lz4` for random, repetitive, and text
  payloads from 1 byte to 100 KB.
- Frame round-trip (pure msgpack + pure LZ4 shim, compression disabled) works
  for text, unicode, bytes, nested maps, and the int64 extension type.
- `EmbeddedBackend` lifecycle, chats, messages, send, event queue, and
  multi-threaded event delivery with a fake engine.
- Built archive contains the module files and `vendor/aiomaxuser`,
  `vendor/msgpack`, `vendor/maxgram_lz4.py`.
- All plugin and vendored sources compile on Python 3.10.

## Open risks

- Whether MAX accepts uncompressed client frames (`flags=0`). The frame format
  says it should; verify with a real token. If not, add a pure LZ4 compressor —
  do not reintroduce native `lz4`.
- Plugin runtime Python version (docs say 3.11) and TLS/certifi behaviour on
  Android.
- Protocol drift: pin the vendored `aiomaxuser` version and keep the daemon
  path as a fallback.
- Memory/CPU: pure msgpack and LZ4 are slower; fine for text, measure before
  enabling media.
