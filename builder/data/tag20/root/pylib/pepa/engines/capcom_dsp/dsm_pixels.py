"""pepa engines.capcom_dsp.dsm_pixels {dsm2,dsm3,dsm5} INPUT.DSP OUTPUT.DSP"""
import argparse
import struct
from pathlib import Path

from pepa.codec.sprite import Tile
from pepa.codec.sprite import dsm as pixels
from pepa.codec.sprite.dsm5 import v5
from pepa.engines.capcom_dsp import dsp


def encode(codec, x, Ks=None, pens=None, rle=(), **settings):
    """Rebuild a DSP, retaining selected stock streams after the DSM section.

    settings go to the codec, such as the weight of DSM5."""
    x.decode_all()
    rle = set(rle)
    if rle.difference(t.idx for t in x.tiles):
        raise ValueError("unknown RLE tile")
    selected = [t for t in x.tiles if t.idx not in rle]
    packed = codec.encode((Tile(t.raw, t.wb) for t in selected), Ks, pens, **settings)
    offsets = {t.idx: off for t, off in zip(selected, packed.offsets, strict=True)}
    section = bytearray(packed.data)
    stock = {}
    for t in x.tiles:
        if t.idx in rle:
            # An odd literal can read one byte past the stream.
            stream = x.sec[0][t.off:t.off + t.clen + 1]
            if stream not in stock:
                stock[stream] = len(section)
                section += stream
            offsets[t.idx] = stock[stream]
    section += bytes(-len(section) % 4)
    data = dsp.assemble(x, bytes(section), offsets)
    stats = dict(packed.stats, old=len(x.d), new=len(data), old_pix=x.sizes[0],
                 new_pix=len(section), rle_tiles=len(rle), tiles=len(x.tiles),
                 raw=sum(t.n for t in x.tiles))
    return data, stats


def verify(codec, new, orig):
    """Count mismatched tiles in trusted encoder output, including stock RLE."""
    y = dsp.DSP(new)
    orig.decode_all()
    section = y.sec[0]
    end = struct.unpack_from("<I", section, 4)[0]
    selected = [t for t in y.tiles if t.off < end]
    decoded = iter(codec.decode_section(section[:end], [t.off for t in selected],
                                        [(t.wb, t.n) for t in selected]))
    bad = 0
    for t, u in zip(orig.tiles, y.tiles, strict=True):
        if (u.wb, u.h) != (t.wb, t.h):
            raise ValueError("changed tile dimensions")
        got = next(decoded).data if u.off < end else dsp.rle_decode(section, u.off, t.n)[0]
        bad += got != t.raw
    if y.sec[1][:len(orig.sec[1])] != orig.sec[1] or y.sec[3] != orig.sec[3]:
        raise ValueError("changed non-pixel data")
    return bad


def main(argv=None):
    codecs = {c.name: c for c in (pixels.v2, pixels.v3, v5)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=codecs)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    codec = codecs[args.format]
    original = dsp.DSP(args.source.read_bytes())
    data, stats = encode(codec, original)
    if verify(codec, data, original):
        raise ValueError("tile mismatch")
    args.output.write_bytes(data)
    print(stats)


if __name__ == "__main__":
    main()
