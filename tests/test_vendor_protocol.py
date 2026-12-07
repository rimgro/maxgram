"""Offline checks for the vendored pure-Python MAX engine."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

VENDOR = Path(__file__).resolve().parents[1] / "vendor"
if str(VENDOR) in sys.path:
    sys.path.remove(str(VENDOR))
sys.path.insert(0, str(VENDOR))

from aiomaxuser.transport import protocol  # noqa: E402


def test_engine_imports_without_native_extensions() -> None:
    from aiomaxuser import Client, Config  # noqa: F401

    assert protocol.PROTOCOL_VERSION == 10


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {"token": "abc", "nested": [1, 2, {"x": True}]},
        {"text": "Привет, MAX! 👋 " * 200, "chatId": protocol.Int64(9007199254740993)},
        {"bin": os.urandom(5000), "empty": b"", "f": 1.5, "neg": -12345},
    ],
)
def test_frame_roundtrip(payload: object) -> None:
    raw = protocol.encode_frame(protocol.Frame(protocol.CMD_REQUEST, 1, 64, payload))
    decoded = protocol.decode_frame(raw)
    assert decoded.payload == payload
    assert decoded.opcode == 64


def test_outgoing_frames_are_not_compressed() -> None:
    raw = protocol.encode_frame(protocol.Frame(protocol.CMD_REQUEST, 1, 64, {"text": "x" * 5000}))
    assert raw[6] == 0


@pytest.mark.parametrize("size", [33, 1000, 50000])
def test_decodes_real_lz4_frames(size: int) -> None:
    lz4_block = pytest.importorskip("lz4.block")
    payload = {"text": "x" * size}
    body = protocol.pack(payload)
    compressed = lz4_block.compress(body, store_size=False)
    flags = min(-(-len(body) // len(compressed)), 255)
    frame = (
        bytes((protocol.PROTOCOL_VERSION, protocol.CMD_RESPONSE))
        + protocol._SEQ_OPCODE.pack(2, 64)
        + bytes((flags,))
        + len(compressed).to_bytes(3, "big")
        + compressed
    )
    assert protocol.decode_frame(frame).payload == payload
