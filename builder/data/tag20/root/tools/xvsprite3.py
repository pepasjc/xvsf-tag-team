"""Build XvSF DSM3 or (--dsm5) DSM5 banks, retaining each tier's stock RLE tile choices."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import struct
import sys

from pepa.codec.sprite import Tile
from pepa.codec.sprite.dsm import v3
from pepa.codec.sprite.dsm5 import v5
from pepa.engines.capcom_dsp.nsp import NSP

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nspfix  # noqa: E402
import xvtiers  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DSM5 = "--dsm5" in sys.argv                     # here and in tools/mktagdisc.py
CODEC, BANKS = (v5, "sprite5") if DSM5 else (v3, "sprite3")
SETTINGS = {"weight": 0} if DSM5 else {}        # the smallest files: no plan loses its RLE tiles


def encode(src, hot=()):
    x = NSP(str(nspfix.source(src)))
    tiles = x.decode_all()
    selected = [t for t in tiles if t.idx not in hot]
    enc = CODEC.encode((Tile(t.raw, t.wb) for t in selected), **SETTINGS)
    if any(t.wb % 8 for t in selected):
        raise ValueError(f"{src}: a row is no multiple of 8 bytes")
    if any(t.raw != d.data for t, d in zip(selected, CODEC.decode(enc), strict=True)):
        raise ValueError(f"{src} tile mismatch")
    offsets = {t.idx: o for t, o in zip(selected, enc.offsets, strict=True)}
    pixels = bytearray(enc.data)
    stock = {}
    for t in tiles:
        if t.idx in hot:
            stream = x.sec[2][t.off:t.off + t.clen]
            if stream not in stock:
                stock[stream] = len(pixels)
                pixels += stream
            offsets[t.idx] = stock[stream]
    pixels += bytes(-len(pixels) % 4)
    if len(pixels) >= 1 << 22:
        raise ValueError("NSP offsets exceed 22 bits")
    table = b"".join(struct.pack("<I", t.word & ~0x3fffff | offsets[t.idx]) for t in tiles)
    return struct.pack("<4I", *x.offs[:3], x.offs[2] + len(pixels)) + x.sec[0] + table + pixels + x.sec[3]


def verify(data, src, hot=()):
    """Check a bank against its exact source; the tiles in hot are the stock streams."""
    x = NSP(str(nspfix.source(src)))
    _, t, p, f = struct.unpack_from("<4I", data)
    if (t, p) != tuple(x.offs[1:3]) or data[16:t] != x.sec[0] or data[f:] != x.sec[3]:
        raise ValueError(f"{src} stale frame data")
    words = [v for v, in struct.iter_unpack("<I", data[t:p])]
    tiles = x.decode_all()
    if any((v ^ a.word) & ~0x3fffff for v, a in zip(words, tiles, strict=True)):
        raise ValueError(f"{src} changed tile attributes")
    pixels, at = data[p:f], [v & 0x3fffff for v in words]
    if any(pixels[at[t.idx]:at[t.idx] + t.clen] != x.sec[2][t.off:t.off + t.clen] for t in tiles if t.idx in hot):
        raise ValueError(f"{src} stale stock tiles")
    if hot:
        pixels = pixels[:min(at[i] for i in hot)]
    cold = [t for t in tiles if t.idx not in hot]
    decoded = CODEC.decode_section(pixels, [at[t.idx] for t in cold], [(a.wb, len(a.raw)) for a in cold])
    if any(t.raw != d.data for t, d in zip(cold, decoded, strict=True)):
        raise ValueError(f"{src} stale pixels")


def convert(job):
    src, tier = job
    target = BUILD / BANKS / tier / src.name
    target.parent.mkdir(parents=True, exist_ok=True)
    hot = set()
    if tier not in ("solo", "nspm_eff"):
        hot = xvtiers.hot(tier, int(src.stem[-2:], 16)) if tier in xvtiers.HOT else hot
    bank = ROOT / "work/sprite3" / src.stem
    if not DSM5 and tier != "solo" and not hot and (bank / "pixels").exists():
        x = NSP(str(nspfix.source(src)))
        data = (bank / "pixels").read_bytes()
        table = (bank / "tiles").read_bytes()
        offsets = [v & 0x3fffff for v, in struct.iter_unpack("<I", table)]
        raw = x.decode_all()
        decoded = CODEC.decode_section(data, offsets, [(t.wb, len(t.raw)) for t in raw])
        if any(t.raw != d.data for t, d in zip(raw, decoded, strict=True)):
            raise ValueError("stale sprite bank")
        out = struct.pack("<4I", *x.offs[:3], x.offs[2] + len(data)) + x.sec[0] + table + data + x.sec[3]
    else:
        out = encode(src, hot)
    target.write_bytes(out)
    return tier, src.name, len(hot), len(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solo", type=Path)
    parser.add_argument("--only-solo", action="store_true", help="leave the other banks as they are")
    parser.add_argument("--dsm5", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    files = ROOT / "disc/files/A"
    jobs = [] if args.only_solo else [(files / "A2/SP_EFF1.NSP", "nspm_eff")]
    if args.solo:
        jobs.extend((p, "solo") for p in sorted(args.solo.glob("SP_PL*.NSP")))
    jobs.extend((p, tier) for p in sorted((files / "A0").glob("SP_PL*.NSP")) if not args.only_solo
                for tier in ("nspm", "nspm4", "nspfat2"))
    with ProcessPoolExecutor(args.workers) as pool:
        for result in pool.map(convert, jobs):
            print(*result, flush=True)
