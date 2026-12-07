from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

from ... import maxgram_lz4
from ... import msgpack

PROTOCOL_VERSION = 10
HEADER_SIZE = 10
COMPRESSION_THRESHOLD = 32
MAX_FRAME_LENGTH = (1 << 24) - 1
MAX_SEQ = 32767
INT64_EXT_TYPE = 1

CMD_REQUEST = 0
CMD_RESPONSE = 1
CMD_ERROR = 3

_SEQ_OPCODE = struct.Struct(">hh")


class Int64(int):
    pass


@dataclass
class Frame:
    cmd: int
    seq: int
    opcode: int
    payload: Any = None


def _default(value: Any) -> Any:
    if isinstance(value, Int64):
        return msgpack.ExtType(INT64_EXT_TYPE, msgpack.packb(int(value)))
    if isinstance(value, tuple):
        return list(value)
    raise TypeError(f"cannot encode {type(value).__name__}")


def _ext_hook(code: int, data: bytes) -> Any:
    if code == INT64_EXT_TYPE:
        return msgpack.unpackb(data)
    return msgpack.ExtType(code, data)


def pack(value: Any) -> bytes:
    return msgpack.packb(value, default=_default, strict_types=True, use_bin_type=True)


def unpack(data: bytes) -> Any:
    return msgpack.unpackb(data, ext_hook=_ext_hook, raw=False, strict_map_key=False)


def encode_frame(frame: Frame) -> bytes:
    body = b"" if frame.payload is None else pack(frame.payload)

    # Outgoing frames are intentionally uncompressed: the plugin cannot ship
    # the native lz4 extension. A zero flag tells the server the body is raw.
    flags = 0

    if len(body) > MAX_FRAME_LENGTH:
        raise ValueError(f"payload is too large: {len(body)} bytes")

    return (
        bytes((PROTOCOL_VERSION, frame.cmd))
        + _SEQ_OPCODE.pack(frame.seq, frame.opcode)
        + bytes((flags,))
        + len(body).to_bytes(3, "big")
        + body
    )


def decode_frame(data: bytes) -> Frame:
    if len(data) < HEADER_SIZE:
        raise ValueError(f"frame is too short: {len(data)} bytes")

    seq, opcode = _SEQ_OPCODE.unpack_from(data, 2)
    frame = Frame(cmd=data[1], seq=seq, opcode=opcode)

    flags = data[6]
    length = int.from_bytes(data[7:10], "big")
    if length == 0:
        return frame
    if len(data) != HEADER_SIZE + length:
        raise ValueError(f"invalid frame length: header {length}, actual {len(data) - HEADER_SIZE}")

    body = data[HEADER_SIZE:]
    if flags:
        body = maxgram_lz4.decompress(body, uncompressed_size=length * flags)

    frame.payload = unpack(body)
    return frame
