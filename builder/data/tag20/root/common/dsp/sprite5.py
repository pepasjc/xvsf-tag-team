"""Adapt the toolkit's DSM5 sprite codec to the PlayStation tag loaders.

The executable only keeps the dispatch and the game's RLE. The decoder is position-independent; the loader copies it
to RAM for each battle and writes its address to a pointer word."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from pepa.engines.capcom_dsp import dlib, dsmpatch
from pepa.systems.ps1.codec import runtime

HERE = Path(__file__).parent
MAGIC = b"DSM5"


def source():
    old = (HERE / "dsm2dec.S").read_text()
    rle = old[old.index("/* the game's byte RLE"):]
    return (HERE / "dsm5entry.S").read_text() + rle[:rle.index("/* =====")]


@lru_cache(None)
def patch(game, dshptr):
    """-> [(address, bytes)], symbols"""
    old = dsmpatch.SRC
    with TemporaryDirectory() as folder:
        path = Path(folder) / "decoder.S"
        path.write_text(source())
        try:
            dsmpatch.SRC = str(path)
            chunks, symbols = dsmpatch.build(game, dshptr=dshptr)
        finally:
            dsmpatch.SRC = old
    for addr, data in chunks:
        bad = dlib.hazards(data, addr)
        if bad:
            raise ValueError(bad)
    return chunks, symbols


@lru_cache(None)
def decoder():
    code = runtime.build("dsm5w", 0x801fd400)
    if code != runtime.build("dsm5w", 0x80101230):
        raise ValueError("the DSM5 decoder depends on its address")
    import fxrec
    code = fxrec.check() + code
    return code + bytes(-len(code) % 8)


# Where the decoder's source may be cut: each part ends with a jump that is always taken.
PARTS = (("setup", "dsm5_dec:"), ("rows", "write:"), ("strip", "sdone:"), ("rare", "op_special:"), ("short", "short:"),
         ("clear", "op_clear:"))


def parts():
    """The decoder for rows of a multiple of 8 bytes as {name: source}, for games that keep it in free executable ranges."""
    text = Path(runtime.__file__).with_name("dsm5.S").read_text().replace("\r\n", "\n")
    text = text[text.index("        .text\n") + len("        .text\n"):text.index("dsm5_end:")]
    out, skip = [], False
    for line in text.split("\n"):
        if line.startswith("#ifdef DSM5_ANYW"):
            skip = True
        elif line.startswith("#endif"):
            skip = False
        elif line.startswith("#"):
            raise ValueError(f"unexpected directive: {line}")
        elif not skip:
            out.append(line)
    text = "\n".join(out)
    cuts = [("\n" + text).index("\n" + label) for _, label in PARTS]
    if cuts != sorted(cuts) or text[:cuts[0]].strip():
        raise ValueError("the decoder's parts moved")
    result = {name: text[a:b] for (name, _), a, b in zip(PARTS, cuts, cuts[1:] + [len(text)], strict=True)}
    for name, body in result.items():
        code = [c for c in (re.sub(r"/\*.*?\*/|^\w+:", "", x).strip() for x in re.sub(r"/\*.*?\*/", "", body, flags=re.S).split("\n")) if c]
        if code[-2].split()[0] not in ("b", "jr"):
            raise ValueError(f"part {name} runs into the next one")
    return result


FREE = {"mshvsf": ((0x8001190c, 0x80011bd4), (0x80013508, 0x80013574))}
DEFINES = """
#define DSM5_RB 0x0300
#define FLAG 8
#define HALF 12
#define REST 16
#define TOP  20
"""


@lru_cache(None)
def resident(game, free):
    """The dispatch with the decoder itself in the executable -> [(address, bytes)], symbols. free: ((start, end), ..)."""
    entry = source()
    old = entry[entry.index("        beqz    $a3, rle\n"):entry.index("        jr      $t9\n        nop\n") + len("        jr      $t9\n        nop\n")]
    # The first load of the decoder goes to the branch's delay slot (harmless for the RLE): every byte of room counts.
    units = parts()
    first = re.match(r"dsm5_dec:\s*(lbu +\$v0, 0\(\$a0\)).*\n", units["setup"])
    units["setup"] = "dsm5_dec:\n" + units["setup"][first.end():]
    entry = entry.replace(old, f"        bnez    $a3, dsm5_dec\n        {first[1]}\n")
    entry += DEFINES + "".join(f'        .section .u_v5{name}, "ax"\n{body}\n' for name, body in units.items())
    config = dsmpatch.GAMES[game]
    before = dsmpatch.SRC, dsmpatch.UNITS, config["free"]
    with TemporaryDirectory() as folder:
        path = Path(folder) / "decoder.S"
        path.write_text(entry)
        try:
            dsmpatch.SRC, dsmpatch.UNITS = str(path), dsmpatch.UNITS + [".u_v5" + name for name, _ in PARTS]
            config["free"] = list(free)
            chunks, symbols = dsmpatch.build(game)
        finally:
            dsmpatch.SRC, dsmpatch.UNITS, config["free"] = before
    for addr, data in chunks:
        bad = dlib.hazards(data, addr)
        if bad:
            raise ValueError(bad)
    return chunks, symbols


def heavy(data, base, budget, size=lambda t: t.clen + 1):
    """Tiles to keep as RLE (or as streams of size(tile) bytes; None: not possible) next to `base` (the same DSP in
    DSM5): at most `budget` more bytes.

    RLE decodes about twice as fast.  A frame is late when one new sprite is large, so a tile counts by the decoded size
    of every sprite it is part of, for each byte it adds."""
    from pepa.engines.capcom_dsp import dsp
    x, y = dsp.DSP(data), dsp.DSP(base)
    x.decode_all()
    end = int.from_bytes(y.sec[0][4:8], "little")
    starts = sorted({t.off for t in y.tiles} | {end - 8})
    before = {a: b - a for a, b in zip(starts, starts[1:])}
    gain, total = {}, len(x.tiles)
    for _, _, parts in x.groups():
        used = {p.tile for p in parts if not p.flags & 128 and p.tile < total}
        work = sum(x.tiles[t].n for t in used)
        for t in used:
            gain[t] = gain.get(t, 0) + work * x.tiles[t].n
    extra = {t: n - before.get(y.tiles[t].off, 0) for t in gain if (n := size(x.tiles[t])) is not None}
    chosen, streams = [], set()
    for t in sorted(extra, key=lambda t: (-gain[t] / max(64, extra[t]), t)):
        o = x.tiles[t].off
        more = 0 if o in streams else extra[t]
        if more <= budget:
            budget -= max(0, more)
            streams.add(o)
            chosen.append(t)
    return tuple(sorted(chosen))


def solo(data, cache, weight=0, rle=(), tables=None):
    """A DSP with its tiles in DSM5, checked against the original pixels. The result is kept in cache.

    tables: counts of literal tables to try; small files do better with few."""
    import struct
    from pepa.codec.sprite.dsm5 import v5
    from pepa.engines.capcom_dsp import dsp, dsm_pixels
    x = dsp.DSP(data)
    key = sha256(data + struct.pack(f"<d{len(rle)}H", weight, *rle) + (repr(tables).encode() if tables else b"")).hexdigest()
    target = Path(cache) / "dsm5" / key
    if target.exists():
        result = target.read_bytes()
    else:
        result = dsm_pixels.encode(v5, x, tables, rle=rle, weight=weight)[0]
    if dsm_pixels.verify(v5, result, x):
        raise ValueError("DSM5 changed a tile")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result)
    return result
