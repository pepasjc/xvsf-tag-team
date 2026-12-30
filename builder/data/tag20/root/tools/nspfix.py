"""Larger tiles for the light pillar of Ken's Shinryuken (SP_PL0A.NSP).

The pillar of the PS1 disc is 128 x 128 pixels, built of 64 parts of 16 x 16 pixels that show two tiles again and again
(tile 1110 in the middle, 1109 at the sides), and up to four objects draw it.  When the frame changes the game builds
all 256 quads in one loop, more than a frame's time.  Here tile 1110 is 32 x 32 and tile 1109 is 16 x 32 pixels, the
pattern of the disc repeated, and the two frames that use them have a part for every larger tile: 20 parts for 64 and
29 for 62.  The picture is the same (tests/test_unit_pillar.py).  Section sizes 0 and 3 and every offset stay.

The flames around Ken: a frame record names the frame the game decodes ahead of time (its third word).  The records of the
flames name themselves, so nothing was ready when the frame changed, up to 10 KB of tiles.  They name the next frame here.
"""
import hashlib
import os
import struct
from functools import lru_cache
from pathlib import Path

KEN = "SP_PL0A.NSP"
SHA1 = "49258af3084789824163c04e1d6f861bd8869804"          # the same on the American and the Japanese disc
EDGE, MIDDLE = 1109, 1110
PILLAR, FOOT = 0x2b7f, 0x21e3                       # part groups: the pillar, its last frame with the foot
LISTS = {PILLAR: (0x23a8, 0x12, {MIDDLE: 0x00, EDGE: 0x02}),          # cell list, its size byte, cells of the new tiles
         FOOT: (0x1ee0, 0x2a, {MIDDLE: 0x08, EDGE: 0x0a})}
MODS = {FOOT: 0x1f22}                               # the modifier stream of the record at 0x1eda, one byte per part

AHEAD = {0x2100: (0x2607, 0x2657), 0x211a: (0x2657, 0x26a7), 0x2134: (0x26a7, 0x26e3), 0x214a: (0x26e3, 0x2729),       # record: (frame it
         0x2162: (0x2729, 0x2607), 0x2074: (0x24a9, 0x2729)}                                                           # names, next frame)


def parts(sec0, at):
    """the part records of a group: [(flags, tile, x, y)] (all of them have 5 bytes here)"""
    out = []
    while True:
        f, lo, hi, x, y = sec0[at:at + 5]; at += 5
        sx, sy = hi >> 4 & 3, hi >> 6
        if 3 in (sx, sy): raise ValueError("a long part record")
        one = lambda v, m: -v if m == 2 else v - 256 if m == 0 and v & 128 else v
        out.append((f, lo | (hi & 15) << 8, one(x, sx), one(y, sy)))
        if f & 0x80: return out


def record(flags, tile, x, y):
    if not (-128 <= x < 128 and -128 <= y < 128): raise ValueError("position")
    return bytes((flags, tile & 255, tile >> 8, x & 255, y & 255))


def rle(raw):
    """literal runs of the game's tile code"""
    return b"".join(bytes((len(raw[i:i + 16]) - 1,)) + raw[i:i + 16] for i in range(0, len(raw), 16))


def merge(group):
    """-> [(part, index of the first part it stands for)]: blocks of equal parts become one part"""
    size = {MIDDLE: (32, 32), EDGE: (16, 32)}
    left = min(x for f, t, x, y in group if t == MIDDLE); top = min(y for f, t, x, y in group if t == MIDDLE)
    out = []; blocks = {}
    for i, (f, t, x, y) in enumerate(group):
        f &= 0x7f
        if t not in size: out.append(((f, t, x, y), i)); continue
        w, h = size[t]
        if t == MIDDLE: x = left + (x - left) // w * w
        key = f, t, x, top + (y - top) // h * h
        if key not in blocks: blocks[key] = 0; out.append((key, i))
        blocks[key] += 1
    if any(n != size[t][0] * size[t][1] // 256 for (f, t, x, y), n in blocks.items()): raise ValueError("a block is not full")
    return out


def ken(data):
    """the file of the disc -> the file with the larger tiles"""
    if hashlib.sha1(data).hexdigest() != SHA1: raise ValueError(KEN + " is not the file of the disc")
    o = struct.unpack_from("<4I", data)
    sec = [bytearray(data[a:b]) for a, b in zip(o, (*o[1:], len(data)))]
    for t, (w, h) in ((MIDDLE, (2, 2)), (EDGE, (1, 2))):
        word, = struct.unpack_from("<I", sec[1], 4 * t); at = word & 0x3fffff
        if word >> 24: raise ValueError(f"tile {t} is not 16 x 16")
        raw = b""
        while len(raw) < 128:
            b = sec[2][at]; at += 1
            if b & 0xf0: raw += bytes(((b & 15) * 17,)) * ((b >> 4) + 1)
            else: raw += sec[2][at:at + b + 1]; at += b + 1
        rows = [raw[i:i + 8] * w for i in range(0, 128, 8)] * h
        struct.pack_into("<I", sec[1], 4 * t, word & 0xc00000 | len(sec[2]) | w - 1 << 24 | h - 1 << 28)
        sec[2] += rle(b"".join(rows))
    sec[2] += bytes(-len(sec[2]) % 4)
    for at, (cells, size, place) in LISTS.items():
        old = parts(sec[0], at); new = merge(old); n = len(old)
        codes = sec[3][cells + 4:cells + 4 + n]
        if at in MODS:                                                # one byte for every part: 0, or 0xff for a hidden one
            m = MODS[at]; mods = bytes(sec[3][m:m + n])
            if set(mods) - {0, 255} or any(mods[i] for i, p in enumerate(old) if p[1] in place): raise ValueError("modifiers of the pillar")
            sec[3][m:m + len(new)] = bytes(mods[i] for _, i in new)
        body = b"".join(record(f | (0x80 if k == len(new) - 1 else 0), t, x, y) for k, ((f, t, x, y), _) in enumerate(new))
        sec[0][at:at + len(body)] = body                              # the records behind it stay as a group nothing shows
        sec[3][cells + 2] = size
        sec[3][cells + 4:cells + 4 + len(new)] = bytes(place.get(old[i][1], codes[i]) for _, i in new)
    for at, (own, following) in AHEAD.items():
        if struct.unpack_from("<H", sec[3], at + 4)[0] != own: raise ValueError("a flame's record")
        struct.pack_into("<H", sec[3], at + 4, following)
    head = [16]
    for s in sec[:3]: head.append(head[-1] + len(s))
    return struct.pack("<4I", *head) + b"".join(sec)


@lru_cache(None)
def _source(path):
    out = Path(__file__).resolve().parents[1] / "work/nspfix" / KEN; data = ken(Path(path).read_bytes())
    if not out.exists() or out.read_bytes() != data:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".%d" % os.getpid()); tmp.write_bytes(data); os.replace(tmp, out)
    return out


def source(path):
    """the file the encoders read for a sprite file of the disc"""
    return _source(str(path)) if Path(path).name == KEN else path
