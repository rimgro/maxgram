"""Minimal pure-Python LZ4 block decoder (for MAX frames)."""

from __future__ import annotations


def decompress(src: bytes, uncompressed_size: int) -> bytes:
    """Decode an LZ4 block. ``uncompressed_size`` is an upper bound."""
    dst = bytearray(uncompressed_size)
    si = 0
    di = 0
    n = len(src)

    while si < n:
        token = src[si]
        si += 1

        literal_len = token >> 4
        if literal_len == 15:
            while True:
                b = src[si]
                si += 1
                literal_len += b
                if b != 255:
                    break

        if literal_len:
            end = si + literal_len
            dst[di : di + literal_len] = src[si:end]
            si = end
            di += literal_len

        if si >= n:
            break

        offset = src[si] | (src[si + 1] << 8)
        si += 2
        if offset == 0 or offset > di:
            raise ValueError(f"invalid LZ4 offset {offset} at {di}")

        match_len = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while True:
                b = src[si]
                si += 1
                match_len += b
                if b != 255:
                    break

        start = di - offset
        if di + match_len > uncompressed_size:
            raise ValueError("LZ4 output overflow")
        for _ in range(match_len):
            dst[di] = dst[start]
            di += 1
            start += 1

    if di != uncompressed_size:
        if di > uncompressed_size:
            raise ValueError(f"LZ4 size mismatch: got {di}, max {uncompressed_size}")
        # python-lz4 returns the real decoded length even if a larger bound is given
        return bytes(dst[:di])
    return bytes(dst)
