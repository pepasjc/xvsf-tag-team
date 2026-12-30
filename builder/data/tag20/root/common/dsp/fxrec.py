"""Fast records for large effects next to DSM5 streams in one sprite file.

After the FX2 idea in pepa-tools (masked words against the row before), with halfwords for MvC's tiles of any even row
width: as large as the game's RLE, decoded in about two thirds of its time.  A record of at least 4 bytes, 2-byte aligned:

    u8 0 (a DSM5 stream never begins with 0), u8 row halfwords | 128 when the rows go bottom to top, u16 offset of the
    literals, masks, literals (u16)

The tile is cut in strips of up to 8 halfwords.  A mask (u32, first halfword in bit 31) holds as many whole rows of the
strip as fit; every strip begins a new one.  1 = literal, 0 = as in the row before; before the first row: transparent.
The records and their decoder (fxrec.S) follow the DSM5 data in the section, whose size word covers both: files without
records pay nothing."""
from functools import lru_cache
from pathlib import Path
import struct

import numpy as np

HERE = Path(__file__).parent


def _pack(rows, up):
    h, w = rows.shape
    masks, literals = [], []
    for x in range(0, w, 8):
        part = rows[:, x:x + 8]
        before = np.vstack([np.full((1, part.shape[1]), 0xffff, part.dtype), part[:-1]])
        n, new = part.shape[1], part != before
        for y in range(0, h, 32 // n):
            bits = new[y:y + 32 // n].ravel()
            masks.append(sum(1 << 31 - i for i in np.flatnonzero(bits).tolist()))
        literals.append(part[new])
    at = 4 + 4 * len(masks)
    return struct.pack(f"<BBH{len(masks)}I", 0, w | up << 7, at, *masks) + np.concatenate(literals).astype("<u2").tobytes()


def encode(data, row_bytes):
    if row_bytes % 2 or not 0 < row_bytes < 256 or not data or len(data) % row_bytes:
        raise ValueError("unsupported tile shape")
    rows = np.frombuffer(data, "<u2").reshape(-1, row_bytes // 2)
    return min(_pack(rows, 0), _pack(rows[::-1], 1), key=len)


def decode(stream, size):
    """-> (pixels, bytes of the record)"""
    zero, w, lit = struct.unpack_from("<BBH", stream)
    up, w, at = w >> 7, w & 127, 4
    if zero or not w or size % (2 * w):
        raise ValueError("not a record of this tile")
    out = np.empty((size // 2 // w, w), "<u2")
    for x in range(0, w, 8):
        n = min(8, w - x)
        row, left = np.full(n, 0xffff, "<u2"), 0
        for y in range(len(out)):
            if left < n:
                mask, = struct.unpack_from("<I", stream, at)
                at, left = at + 4, 32
            for i in range(n):
                if mask >> left - 1 & 1:
                    row[i], = struct.unpack_from("<H", stream, lit)
                    lit += 2
                left -= 1
            out[y, x:x + n] = row
    return (out[::-1] if up else out).tobytes(), lit


def _build(text, end):
    from tempfile import TemporaryDirectory
    from pepa.systems.ps1.codec import toolchain
    built = []
    with TemporaryDirectory() as folder:
        path = Path(folder) / "fxrec.S"
        path.write_text(text)
        for origin in (0x801fd400, 0x80101230):
            code, symbols = toolchain.assemble(str(path), origin, folder)
            code = code[:symbols[end] - origin]
            if toolchain.hazards(code, origin):
                raise ValueError("load delay in fxrec.S")
            built.append(code)
    if built[0] != built[1]:
        raise ValueError("the routine depends on its address")
    return built[0]


@lru_cache(None)
def routine():
    return _build((HERE / "fxrec.S").read_text(), "fxrec_end")


@lru_cache(None)
def check():
    """Goes in front of the DSM5 decoder: a record goes to the routine at the end of its section."""
    return _build(f"""
        .set    noreorder
        .set    noat
        .text
        lbu     $v0, 0($a0)
        lw      $t9, 4($a3)
        bnez    $v0, check_end
        addu    $t9, $t9, $a3
        addiu   $t9, $t9, {-len(routine())}
        jr      $t9
        nop
        .globl  check_end
check_end:
""", "check_end")


def heavy(data, base, budget):
    """The tiles of the largest sprites, for records that take at most `budget` more bytes than in `base` (DSM5)."""
    import sprite5
    return sprite5.heavy(data, base, budget - len(routine()), lambda t: len(encode(t.raw, t.wb)) + 1 if t.wb % 2 == 0 else None)


def solo(data, base, budget, cache):
    """sprite5.solo() with the tiles heavy() finds as records."""
    from hashlib import sha256
    from pepa.engines.capcom_dsp import dsp
    key = sha256(b"kept streams" + data + base + routine() + struct.pack("<I", budget)).hexdigest()
    target = Path(cache) / "fxrec" / key
    if not target.exists():
        x = dsp.DSP(data)
        x.decode_all()
        result = build(x, set(heavy(data, base, budget)), base)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result)
    return target.read_bytes()


def cut(base, records):
    """The DSM5 section of the file `base` without the streams that only the tiles `records` use -> section, {tile: offset}.
    The other streams and the shared tables stay as they are, so every other tile decodes as fast as before."""
    from pepa.engines.capcom_dsp import dsp
    d = dsp.DSP(base, 0)
    section = bytearray(d.sec[0])
    end, = struct.unpack_from("<I", section, 4)
    if section[:4] != b"DSM5" or any(t.off >= end for t in d.tiles):
        raise ValueError("not a file with only DSM5 tiles")
    edges = sorted({t.off for t in d.tiles}) + [end]
    kept = {t.off for t in d.tiles if t.idx not in records}
    last = edges[0] & ~1                                    # streams are stored in swapped byte pairs: whole pairs move
    out, moved = bytearray(section[:last]), {}
    for a, b in zip(edges, edges[1:]):
        if a in kept:
            b += b & 1
            start = max(a & ~1, last)
            for o in (o for o in kept if start <= o < b):
                moved[o] = len(out) + o - start
            out += section[start:b]
            last = b
    return out, {t.idx: moved[t.off] for t in d.tiles if t.idx not in records}


def only(x):
    """The decoded DSP x with every tile as a record: no DSM5 stream, no tables of its decoder."""
    from pepa.engines.capcom_dsp import dsp
    section, at, offsets = bytearray(b"DSM5" + bytes(4)), {}, {}
    for t in x.tiles:
        record = encode(t.raw, t.wb) if t.n else b""
        if record and decode(record, t.n) != (t.raw, len(record)):
            raise ValueError("record")
        if record not in at:
            section += bytes(len(section) % 2)
            at[record] = len(section)
            section += record
        offsets[t.idx] = at[record]
    section += bytes(-len(section) % 4) + routine()
    struct.pack_into("<I", section, 4, len(section))
    return dsp.assemble(x, bytes(section), offsets)


def build(x, records, base, out=()):
    """The sprite file `base` (DSM5) with the tiles `records` (indices) of the decoded DSP x as records, checked.  out: tiles to
    leave out (their entries lead to another tile)."""
    from pepa.codec.sprite.dsm5 import READ_AHEAD, v5
    from pepa.engines.capcom_dsp import dsp
    out = set(out)
    plain = [t for t in x.tiles if t.idx not in records and t.idx not in out]
    section, offsets = cut(base, records | out)
    at = {}
    section += bytes(READ_AHEAD + -(len(section) + READ_AHEAD) % 4)       # the decoder reads past the last stream
    struct.pack_into("<I", section, 4, len(section))
    decoded = v5.decode_section(bytes(section), [offsets[t.idx] for t in plain], [(t.wb, t.n) for t in plain]) if plain else []
    if any(got.data != t.raw for t, got in zip(plain, decoded, strict=True)):
        raise ValueError("DSM5 changed a tile")
    for i in sorted(records - out):
        t = x.tiles[i]
        record = encode(t.raw, t.wb)
        if decode(record, t.n) != (t.raw, len(record)):
            raise ValueError("a record changed a tile")
        if record not in at:
            section += bytes(-len(section) % 2)
            at[record] = len(section)
            section += record
        offsets[i] = at[record]
    offsets.update({i: min(offsets.values()) for i in out})
    section += bytes(-len(section) % 4) + routine()
    struct.pack_into("<I", section, 4, len(section))
    return dsp.assemble(x, bytes(section), offsets)
