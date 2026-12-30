"""Sprite files with part of the effects at full resolution (2 MB tiers dsm_fxN, build.py mvc --full-effects;
with --dsm5 the tiers dsm5fxN and dsm5fx, build.py mvc --sprite5).

The 2 MB sprite files keep the effect tiles at half resolution (fxhalf.py).  Here whole effect animations get their
stock tiles back, the ones with the most visible loss per byte first, until the encoded file is N KB larger than the
half-resolution one.  A tile that two effects share is full size in both.  Groups, animations and the tile order stay
stock, so a file can replace the plain DSM3 one (sprite3tiers.py mvc --fx).

    python fullfx.py [--caps 4,8,16] [--workers N] [CC ...]    -> work/dsp/fx/dsm3_fx<N>/PLxx_10.DSP + effects.json
    python fullfx.py --dsm5 [--workers N] [CC ...]             -> work/dsp/fx/dsm5fx<N>, dsm5fx (every effect), effects5.json
The DSM5 files are dsm5w1 with the streams of some effects replaced: no other sprite takes longer to decode.  Their
full-size tiles are fast records (common/dsp/fxrec.py), which take less time than the half-size tiles in DSM5 did.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import struct
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
ROOT = GAME.parents[1]
sys.path[:0] = [str(HERE.parent / "cuts"), str(ROOT / "common/dsp")]
import fxrec  # noqa: E402
from pepa.codec.sprite.dsm import v3  # noqa: E402
from pepa.codec.sprite.dsm5 import v5  # noqa: E402
from pepa.core import config  # noqa: E402
from pepa.engines.capcom_dsp import dsp, dsm_pixels  # noqa: E402

CAPS = (4, 8, 16)
CAPS5 = (2, 8, 0)                                # KB more than dsm5w1; 0: every effect
CHARS = [c for c in range(1, 0x17) if c != 0x11]
# asked for by name: Captain America's shield, Venom's web, Spider-Man's web shield, cocoon and big web (animations)
FIRST = {2: [(24, i) for i in range(3, 26)] + [(30, i) for i in range(16)], 6: [(24, 0), (24, 1)],
         7: [(21, i) for i in range(2, 8)] + [(24, 6), (24, 7), (24, 23), (24, 24)]}


def pair(c):
    """(stock DSP, half-resolution DSP, label)"""
    b, base, label = dsp.char_dsp("mvc", c)
    h = (Path(config.get("MVC_FXTREE")) / "games/mvc/work/dsp/files" / (label + ".A0")).read_bytes()
    x, y = dsp.DSP(b, base), dsp.DSP(h, struct.unpack_from("<I", h, 12)[0])
    x.decode_all()
    y.decode_all()
    assert x.sec[1] == y.sec[1] and x.sec[3][:len(y.sec[3])] == y.sec[3][:len(x.sec[3])] and len(x.tiles) == len(y.tiles)
    return x, y, label


def merged(x, y, keep):
    """y with the stock tiles `keep`"""
    pix, table, at = bytearray(y.sec[0]), bytearray(y.sec[2]), {}
    for i in sorted(keep):
        t = x.tiles[i]
        if t.off not in at:
            at[t.off] = len(pix)
            pix += x.sec[0][t.off:t.off + t.clen]
        table[5 * i:5 * i + 5] = struct.pack("<I", at[t.off])[:3] + t.ent[3:]
    pix += bytes(-len(pix) % 4)
    o = [0x14, 0x14 + len(pix)]
    o += [o[1] + len(y.sec[1]), o[1] + len(y.sec[1]) + len(table)]
    z = dsp.DSP(struct.pack("<5I", 8, *o) + bytes(pix) + y.sec[1] + bytes(table) + y.sec[3], 0)
    z.decode_all()
    for a, b, d in zip(x.tiles, y.tiles, z.tiles):
        assert d.raw == (a if a.idx in keep else b).raw and d.ent[3:] == (a if a.idx in keep else b).ent[3:]
    return z


def lost(t):
    """opaque pixels that change when the tile is drawn from every second pixel, twice as large"""
    a = np.frombuffer(t.raw, np.uint8).reshape(t.h, t.wb)
    im = np.stack([a & 15, a >> 4], 2).reshape(t.h, -1)
    h = np.repeat(np.repeat(im[::2, ::2], 2, 0), 2, 1)[:t.h, :im.shape[1]]
    return int(((im != h) & ((im > 0) | (h > 0))).sum())


def order(c, x, y, label):
    """[(animation, tiles)], best first"""
    import cutrules
    flagged = {t.idx for t in y.tiles if t.flag}
    alias = {}
    for i in flagged:
        alias.setdefault(x.tiles[i].off, set()).add(i)
    loss = {i: lost(x.tiles[i]) for i in flagged}
    vol = {int(k): v for k, v in json.loads((GAME / "work/dsp/hot" / (label + ".json")).read_text()).items()}
    groups = {g[0]: {p.tile for p in g[2]} for g in x.groups()}
    starts = sorted(groups)
    a = cutrules.Anim(c)
    units = []
    for k, recs in a.anims.items():
        tiles = set()
        for g in set(cutrules.seq(recs)):
            for i in groups[starts[g]] & flagged:
                tiles |= alias[x.tiles[i].off]
        if tiles:
            units.append((k, frozenset(tiles)))
    out, done = [], set()
    while units:
        def score(u):
            new = u[1] - done
            if not new:
                return (2, 0)
            cost = sum({x.tiles[i].off: x.tiles[i].clen for i in new}.values())
            seen = sum(1 for i in new if vol.get(i)) / len(new)
            return (u[0] in FIRST.get(c, ()), sum(loss[i] for i in new) * (1 + 2 * seen) / cost)
        best = max(units, key=score)
        units.remove(best)
        out.append(best)
        done |= best[1]
    rest = flagged - done
    return out + ([(None, frozenset(rest))] if rest else [])


def streams(data):
    """{tile: (stream offset, encoded bytes)} of an encoded file"""
    off = [t.off for t in dsp.DSP(data, 0).tiles]
    edge = sorted(set(off))
    end = dict(zip(edge, edge[1:] + [struct.unpack_from("<I", data, 8)[0] - 0x14]))
    return {i: (o, end[o] - o) for i, o in enumerate(off)}


def job(a):
    c, caps, five = a
    codec, base_dir, name = (v5, "dsm5w1", "dsm5fx") if five else (v3, "dsm3", "dsm3_fx")
    x, y, label = pair(c)
    units, flagged = order(c, x, y, label), {t.idx for t in y.tiles if t.flag}
    data = (GAME / "work/dsp/fx" / base_dir / (label + ".DSP")).read_bytes()
    base = len(data)                                 # the size the caps count from
    def encoded(keep):
        z = merged(x, y, keep)
        if five:
            return fxrec.build(z, keep, data)
        out = dsm_pixels.encode(codec, z)[0]
        assert dsm_pixels.verify(codec, out, z) == 0
        return out
    half = streams(data)
    everything = encoded(flagged)
    full = streams(everything)
    total = sum(lost(x.tiles[t.idx]) for t in y.tiles if t.flag) or 1
    rows = []
    for cap in caps:
        limit = cap * 1024 or 1 << 20

        def grow(tiles):
            return sum(dict(full[i] for i in tiles).values()) - sum(dict(half[i] for i in tiles).values())
        room, last = limit, None
        while last is None or len(last) - base > limit:     # the sum of the streams is a little off: try again
            room -= max(128, len(last) - base - limit) if last else 0
            keep, names = set(), []
            for anim, tiles in units:
                if grow(keep | tiles) <= room:
                    keep |= tiles
                    names.append(anim)
            last = everything if keep == flagged else encoded(keep)
        folder = GAME / "work/dsp/fx" / (name + (str(cap) if cap else ""))
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / (label + ".DSP")
        f.unlink(missing_ok=True)
        if keep and (not rows or len(keep) > rows[-1]["tiles"] or not cap):
            f.write_bytes(last)
        rows.append(dict(cap=cap, bytes=len(last) - base, tiles=len(keep),
                         loss_left=round(1 - sum(lost(x.tiles[i]) for i in keep) / total, 3),
                         animations=["%d.%d" % n for n in names if n]))
    return label, sum(t.flag for t in y.tiles), rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chars", nargs="*", type=lambda s: int(s, 16))
    ap.add_argument("--caps")
    ap.add_argument("--dsm5", action="store_true")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    caps = [int(v) for v in args.caps.split(",")] if args.caps else CAPS5 if args.dsm5 else CAPS
    log = GAME / "work/dsp/fx" / ("effects5.json" if args.dsm5 else "effects.json")
    report = json.loads(log.read_text()) if log.exists() else {}
    with ProcessPoolExecutor(args.workers) as pool:
        for label, n, rows in pool.map(job, [(c, caps, args.dsm5) for c in args.chars or CHARS]):
            report[label] = rows
            print(label, "%d half tiles" % n, *("| +%d KB: %d B, %d tiles, %.0f %% of the loss left" % (
                r["cap"], r["bytes"], r["tiles"], 100 * r["loss_left"]) for r in rows), flush=True)
    log.write_text(json.dumps(report))
