# Embedded (all-in-plugin) mode

Goal: the exteraGram plugin connects to MAX by itself — no PC, no daemon, no Termux.

## Why it needs work

`aiomaxuser` is pure Python except two native imports:

| Import | Problem | Fix |
|---|---|---|
| `msgpack` | C extension; PyPI wheel is desktop-only | Bundle the pure-Python fallback (`msgpack/fallback.py`, Apache-2.0) |
| `lz4.block` | C extension only | Bundle a pure-Python LZ4 block decoder; disable compression on send |

Everything else (`websockets`, `httpx`, `python-socks`) is pure Python and can be installed by Elyx's PIP controller or bundled as pure wheels.

Also, `aiomaxuser==1.0.0` on PyPI uses Python 3.12 f-string syntax in `api/media.py` (nested same quotes), while the plugin runtime is Python 3.11. The vendored copy must patch that one line.

## Plan

1. **Vendor** `aiomaxuser` into `plugin/vendor/aiomaxuser` (MIT, keep `LICENSE`).
2. **Patch** the vendored copy:
   - `api/media.py`: fix the f-string quoting for Python 3.11.
   - `transport/protocol.py`: import `maxgram_lz4` instead of `lz4.block`; never compress outgoing frames (`flags = 0`); decode incoming frames with the pure decoder.
3. **Vendor** pure msgpack: copy `msgpack/{__init__,fallback,exceptions,ext}.py` without `_cmsgpack*.so`; `__init__` falls back automatically. Keep the Apache-2.0 notice.
4. **Add** `plugin/vendor/maxgram_lz4.py`: pure-Python LZ4 block decoder. `uncompressed_size` is an upper bound; return the real decoded length (matches `python-lz4` behaviour).
5. **Elyx metadata**: `requirements: "websockets>=15, httpx>=0.27"` (both pure). Optional: `python-socks[asyncio]` for proxy.
6. **Runtime**: run the client in a background thread with its own `asyncio` loop; push events into a `queue.Queue` for the UI thread. Start on plugin enable, stop on disable.
7. **Settings**: `token`, `device_id`, mode `standalone | daemon`, daemon URL/key. Token and device ID come from `web.max.ru` DevTools → Local Storage (`__oneme_auth`, `__oneme_device_id`), stored 0600.
8. **Fallback**: keep daemon mode; standalone is the default.

## Verified locally

- Pure LZ4 decoder matches `python-lz4` for random, repetitive, and text payloads from 1 byte to 100 KB.
- Frame round-trip (pure msgpack + pure LZ4 shim, compression disabled) works for text, unicode, bytes, nested maps, and the int64 extension type.
- Only `api/media.py` fails Python 3.10/3.11 compilation; every other module compiles.

## Open risks

- Whether MAX accepts uncompressed client frames (`flags=0`). The frame format says it should; verify with a real token. If not, add a pure LZ4 compressor.
- Plugin runtime Python version (docs say 3.11) and TLS/certifi behaviour on Android.
- Protocol drift: pin the vendored `aiomaxuser` version and keep the daemon path as a fallback.
- Memory/CPU: pure msgpack and LZ4 are slower; fine for text, measure before enabling media.
