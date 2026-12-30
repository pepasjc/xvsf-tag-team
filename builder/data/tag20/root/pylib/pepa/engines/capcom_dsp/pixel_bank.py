"""DSP indexing and stock RLE fallback for byte-width pixel sections."""
import struct

from pepa.codec.sprite import Bank, Tile
from pepa.engines.capcom_dsp import dsp


def encode(codec, x, rle, **options):
    x.decode_all()
    rle = set(rle)
    if rle.difference(t.idx for t in x.tiles):
        raise ValueError("unknown RLE tile")
    unique = {}
    for t in x.tiles:
        if t.idx not in rle:
            unique.setdefault((t.wb, t.raw), len(unique))
    bank = codec.encode((Tile(raw, width) for width, raw in unique), **options)
    section = bytearray(bank.data)
    offsets = {}
    stock = {}
    for t in x.tiles:
        if t.idx in rle:
            # Odd literals read one extra byte.
            stream = x.sec[0][t.off:t.off + t.clen + 1]
            if stream not in stock:
                stock[stream] = len(section)
                section.extend(stream)
            offsets[t.idx] = stock[stream]
        else:
            offsets[t.idx] = bank.offsets[unique[t.wb, t.raw]]
    section.extend(bytes(-len(section) % 4))
    new = dsp.assemble(x, section, offsets)
    stats = dict(old=len(x.d), new=len(new), old_pix=x.sizes[0], new_pix=len(section),
                 model=bank.offsets[0], rle_tiles=len(rle), tiles=len(x.tiles), uniq=len(unique))
    return new, bank, stats


def verify(codec, new, orig):
    y = dsp.DSP(new)
    orig.decode_all()
    section = y.sec[0]
    end = struct.unpack_from("<I", section, 4)[0]
    selected = [t for t in y.tiles if t.off < end]
    bank = Bank(section[:end], tuple(t.off for t in selected), tuple(t.n for t in selected))
    decoded = iter(codec.decode(bank))
    bad = 0
    for t, u in zip(orig.tiles, y.tiles, strict=True):
        if (u.wb, u.h) != (t.wb, t.h):
            raise ValueError("changed tile dimensions")
        got = next(decoded) if u.off < end else dsp.rle_decode(section, u.off, t.n)[0]
        bad += got != t.raw
    if y.sec[1][:len(orig.sec[1])] != orig.sec[1] or y.sec[3] != orig.sec[3]:
        raise ValueError("changed non-pixel data")
    return bad
