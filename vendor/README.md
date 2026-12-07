# Vendored engine

Pure-Python MAX engine, so it can run both in the daemon and inside the
exteraGram plugin (no native wheels on Android).

Consumers:

- `maxgram` (daemon/CLI) imports the engine as `vendor.aiomaxuser`, so no
  `sys.path` manipulation is needed.
- `plugin/build.sh` copies this whole tree into the Elyx archive under
  `vendor/`; it is not stored a second time in git. The plugin imports
  `vendor.aiomaxuser` as a normal local package (the Elyx entry module has no
  `__file__`).


| Path | Origin | License |
|---|---|---|
| `aiomaxuser/` | [`mochensky/aiomaxuser`](https://github.com/mochensky/aiomaxuser) `1.0.0` | MIT (`aiomaxuser/LICENSE`) |
| `msgpack/` | `msgpack==1.2.4`, pure-Python fallback only | Apache-2.0 (`msgpack/COPYING`) |
| `maxgram_lz4.py` | our pure-Python LZ4 block decoder | MIT (repo root) |

## Patches applied to aiomaxuser

1. `api/media.py` — the PyPI release uses Python 3.12 nested-quote f-string
   syntax, which fails on the plugin runtime (3.11). Rewritten with string
   concatenation.
2. `transport/protocol.py` — imports `maxgram_lz4` and `msgpack` from the
   `vendor` package (`from ... import ...`) instead of the native `lz4.block`,
   and never compresses outgoing frames (`flags = 0`). Incoming compressed
   frames are decoded by the pure Python decoder.

No other behavior is changed.

## Update procedure

```bash
pip download aiomaxuser==<version> --no-deps -d /tmp/aiomaxuser
# extract the wheel into vendor/aiomaxuser, drop __pycache__/*.pyc
# re-apply the two patches above
python -m pytest tests/test_vendor_protocol.py
```

`msgpack` is copied from an installed `msgpack` package without
`_cmsgpack*.so`; its `__init__` automatically falls back to `fallback.py`.
