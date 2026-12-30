"""Adapt the toolkit's DSM3 and G4 streams to the PlayStation tag loaders."""
from functools import lru_cache
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from pepa.codec.sprite.groups import g4, split
from pepa.engines.capcom_dsp import dlib, dsmpatch
from pepa.systems.ps1.codec import runtime


def source():
    """Keep the game's RLE and section dispatch. Split DSM3 at closed branches."""
    prefix = Path(__file__).with_name("dsm2dec.S").read_text().split(".section .u_setup")[0]
    prefix = prefix.replace("0x324d", "0x334d").replace("0x0305", "0x0205").replace("0x030c", "0x020c")
    body = Path(runtime.__file__).with_name("dsm.S").read_text().split(".text\n", 1)[1]
    body = body.replace("dsm2_dec:", "dsm_dec:").replace("dret", "dsm_return")
    for name, symbol in zip(("setup", "loop", "run", "fill", "long", "refill", "escape"),
                            ("dsm_dec", "msym", "mspecial", "mfill", "mlong", "mrefill", "mesc"), strict=True):
        if body.count("\n" + symbol + ":") != 1 and not body.startswith(symbol + ":"):
            raise ValueError(f"missing runtime label {symbol}")
        body = body.replace(symbol + ":", f'.section .u_{name}, "ax"\n{symbol}:')
    body = body.replace("6:      andi    $t3", ' .section .u_context, "ax"\n6:      andi    $t3')
    return prefix + "\n#define DSM3\n#define O_LUT 4364\n#define CTX0 0x1000\n" + body


@lru_cache(None)
def patch(game, dshptr=None, dsaptr=None):
    cfg = dsmpatch.GAMES[game]
    old = dsmpatch.SRC, cfg["free"], dsmpatch.UNITS
    with TemporaryDirectory() as folder:
        path = Path(folder) / "decoder.S"
        path.write_text(source())
        try:
            dsmpatch.UNITS = dsmpatch.UNITS + [".u_refill", ".u_escape", ".u_context"]
            dsmpatch.SRC = str(path)
            if game == "mshvsf":
                cfg["free"] = [(0x8001190c, 0x80011bd4), (0x80013508, 0x80013574)]
            chunks, symbols = dsmpatch.build(game, dshptr=dshptr, dsaptr=dsaptr)
        finally:
            dsmpatch.SRC, cfg["free"], dsmpatch.UNITS = old
    for addr, data in chunks:
        bad = dlib.hazards(data, addr)
        if bad:
            raise ValueError(bad)
    return chunks, symbols


def nsp_groups(data):
    """Map original NSP offsets to G4 lookup keys. DSP adds one byte per part."""
    expanded = bytearray()
    offsets = {}
    pos = 0
    while pos + 5 <= len(data):
        start = pos
        parts = bytearray()
        count = 0
        while True:
            mode = data[pos + 2] >> 4
            end = pos + 5 + ((mode & 3) == 3) + (mode >> 2 == 3)
            if end > len(data):
                raise ValueError("short NSP record")
            parts += data[pos:pos + 3] + b"\0" + data[pos + 3:end]
            last = data[pos] & 128
            pos = end
            count += 1
            if last:
                break
            if pos + 5 > len(data):
                raise ValueError("unterminated NSP group")
        offsets[start] = len(expanded)
        expanded += struct.pack("<HI", count, 0) + parts
    expanded += data[pos:]
    return g4.pack(bytes(expanded)), offsets


def nsp_restore(packed):
    groups, tail = split(g4.unpack(packed))
    return b"".join(r[:3] + r[4:] for _, _, _, parts in groups for _, r in parts) + tail


def pack_groups(section, starts=None):
    return _pack_groups(bytes(section), None if starts is None else tuple(starts))


@lru_cache(128)
def _pack_groups(section, starts):
    packed = g4.pack(section, starts)
    if starts:
        # Explicit offsets suppress tail detection. Retain any bytes after
        # the final live part, including an emptied final group's padding.
        off = starts[-1]
        parts = split(section[off:], [0])[0][0][3]
        end = off + 6 + sum(len(r) for _, r in parts)
        tail = section[end:]
        packed = packed[:12] + struct.pack("<H", len(tail)) + packed[14:-4] + tail + packed[-4:]
    restored = g4.unpack(packed)
    if restored != section:
        # Cut tiers leave unused bytes between groups. Compare only live records.
        if starts is None or split(restored, starts) != split(section, starts):
            raise ValueError("G4 changed a group")
    return packed


def rle_tiles(data):
    """The tiles a hot tier file keeps in the stock RLE form, behind its DSM3 section."""
    from pepa.engines.capcom_dsp import dsp
    x = dsp.DSP(data)
    end = struct.unpack_from("<I", x.sec[0], 4)[0]
    return [t.idx for t in x.tiles if t.off >= end]


def solo(data, cache, rle=()):
    from hashlib import sha256
    from pepa.codec.sprite.dsm import v3
    from pepa.engines.capcom_dsp import dsp, dsm_pixels
    x = dsp.DSP(data)
    key = sha256(data + struct.pack(f"<{len(rle)}H", *rle)) if rle else sha256(data)
    target = Path(cache) / "dsm3" / key.hexdigest()
    target.parent.mkdir(parents=True, exist_ok=True)
    result = target.read_bytes() if target.exists() else dsm_pixels.encode(v3, x, rle=rle)[0]
    if dsm_pixels.verify(v3, result, x):
        raise ValueError("DSM3 changed a tile")
    if not target.exists():
        target.write_bytes(result)
    return result
