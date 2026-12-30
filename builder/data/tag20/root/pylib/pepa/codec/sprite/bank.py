"""Reference decoding for trusted, byte-width DSM1 and DSA1 streams."""
import struct

import numpy as np

from pepa.codec.sprite import Bank


def decode_streams(bank: Bank, magic, decode_tile, *args):
    if struct.unpack_from("<II", bank.data) != (magic, len(bank.data)):
        raise ValueError("wrong pixel format or section size")
    mem = np.frombuffer(bank.data + bytes(16), np.uint8)
    out = np.empty(max(bank.sizes, default=0), np.uint8)
    tiles = []
    for offset, size in zip(bank.offsets, bank.sizes, strict=True):
        if not 12 <= offset < len(bank.data) or not bank.data[offset] or size <= 0 or size % bank.data[offset]:
            raise ValueError("invalid tile offset or dimensions")
        used = decode_tile(mem, offset, size, 0, out, *args)
        if offset + used > len(bank.data):
            raise ValueError("tile stream extends beyond section")
        tiles.append(out[:size].tobytes())
    return tiles
