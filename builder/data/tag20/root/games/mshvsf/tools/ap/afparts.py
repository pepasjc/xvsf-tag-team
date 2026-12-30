"""Arcade frame sets for tag battles: part of the restored animations, inside a RAM budget.

    python afparts.py SET OUT [--budgets 8,16,32] [--chars 1,2] [--stats] [--save]

SET is a build8.py output folder (SP_PLxx.DSP + PLxx.AP8).  Four fighters do not leave room for whole sets, so for every
character this writes one smaller set per budget (KB of RAM on top of the plain DSM3 / G4 file) to OUT/1, OUT/2 ...
in the same format.  An animation is restored whole or not at all, and a bigger set contains the smaller ones.

Order: animations by seen restored records per byte.  How often a record is seen comes from the play volume of the
stock frame it shows today (work/dsp/hot/SP_PLxx.json, decoded bytes per tile in random fights): an animation that
fights never reach (win poses, endings) comes last.  How many fit a budget is in afcounts.json; --save measures it again
(slow) and writes the table, --measure measures without writing.
"""
import argparse
import json
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
ROOT = GAME.parents[1]
sys.path[:0] = [str(ROOT / "common/dsp"), str(ROOT / "tools/ap"), str(ROOT / "tools"), str(HERE), str(GAME / "tools/tagload")]
import afcore  # noqa: E402
from pepa.engines.capcom_dsp import dsp  # noqa: E402

BUDGETS = (8, 16, 32)
STOCK11 = False                     # the Japanese disc: Norimaro's own frames (no norijp.py)
DSM_RATIO = 0.72                    # DSM3 bytes per stock RLE byte, for the budget estimate; build() measures the file


def groups_at(x, offsets):
    """{offset: parts}, {offset: 4 header bytes} (stock sections have bytes between groups: no sequential walk)"""
    sec, parts, hdr = x.sec[1], {}, {}
    for o in offsets:
        p, g = o + 6, []
        for _ in range(struct.unpack_from("<H", sec, o)[0]):
            g.append(dsp.parse_part(sec, p))
            p += g[-1].size
        assert p <= len(sec)
        parts[o], hdr[o] = g, sec[o + 2:o + 6]
    return parts, hdr


class Set:
    """the full set of one character, split into its animations"""

    def __init__(self, a0, stock, raw, ap8, volume):
        magic, self.blob, self.old, self.count, n = struct.unpack_from("<5I", ap8)
        assert magic == 0x3138414D
        self.new_ids = struct.unpack_from("<%dI" % (self.count - self.old), ap8, 20)
        self.patch = dict(struct.iter_unpack("<2I", ap8[20 + 4 * (self.count - self.old):]))
        assert len(self.patch) == n
        self.a0, self.x, self.s = a0, dsp.DSP(raw), dsp.DSP(stock)
        self.x.decode_all()
        for i in (1, 2):
            assert self.x.sec[i][:len(self.s.sec[i])] == self.s.sec[i], "the stock part of section %d changed" % i
        self.nt = len(self.s.tiles)
        self.groups, self.hdr = groups_at(self.x, {o for o, _, _ in self.s.groups()} | {i & 0xFFFF for i in self.new_ids})
        self.stream = [self.x.sec[0][t.off:t.off + t.clen + 1] for t in self.x.tiles]
        self.vol = volume
        self.units = self._units()

    def u16(self, a):
        return struct.unpack_from("<H", self.a0, a)[0]

    def _walks(self):
        h = struct.unpack_from("<4I", self.a0, self.blob)
        t = self.blob + h[0]
        n = self.u16(t) // 2
        g = [self.u16(t + 2 * i) for i in range(n)]
        for k in range(n):
            if not g[k]:
                continue
            end = min([x for x in g if x > g[k]] + [h[1] - h[0]])
            for j in range((end - g[k]) // 2):
                a, out = self.blob + h[1] + self.u16(t + g[k] + 2 * j), []
                while len(out) < 400:
                    w = self.u16(a + 2)
                    out.append((a, self.a0[a] | (w >> 12 & 7) << 8))
                    if w >> 15:
                        break
                    a += 4
                yield (k, j), out

    def _seen(self, frame):
        """how often fights decode the stock frame"""
        off = struct.unpack_from("<I", self.a0, self.blob + struct.unpack_from("<I", self.a0, self.blob + 8)[0] + 4 * frame)[0] & 0xFFFF
        g = self.groups.get(off)
        if not g:
            return 0.0
        return min(self.vol.get(p.tile, 0) / self.x.tiles[p.tile].n for p in g if p.tile < self.nt) if g else 0.0

    def _units(self):
        """animations with restored records (afcore.join)"""
        stock = {a: f for _, recs in self._walks() for a, f in recs}
        units, names = afcore.join([(name, [a for a, _ in recs]) for name, recs in self._walks()], self.patch)
        out = []
        for recs in units.values():
            frames = {self.patch[a] for a in recs}
            tiles = {p.tile for f in frames if f >= self.old for p in self.groups[self.new_ids[f - self.old] & 0xFFFF] if p.tile >= self.nt}
            out.append(dict(records=recs, frames=frames, tiles=tiles, seen=sum(self._seen(stock[a]) for a in recs),
                            names=sorted(n for r in recs for n in names.get(r, []))))
        return out

    def cost(self, unit, tiles, frames):
        """estimated RAM of the unit's frames and tiles that are not in the set yet"""
        px = sum(len(self.stream[t]) for t in unit["tiles"] - tiles) * DSM_RATIO + 4 * len(unit["tiles"] - tiles)
        gr = sum(5 + 4.2 * len(self.groups[self.new_ids[f - self.old] & 0xFFFF]) for f in unit["frames"] - frames if f >= self.old)
        return px + gr + 1

    def build(self, units):
        """-> (sprite file, AP8 patch) with these units only"""
        frames = sorted(f for f in set().union(*(u["frames"] for u in units), set()) if f >= self.old)
        tiles = sorted(set().union(*(u["tiles"] for u in units), set()))
        number = {t: self.nt + i for i, t in enumerate(tiles)}
        sec0, sec1, sec2 = bytearray(self.x.sec[0][:len(self.s.sec[0])]), bytearray(self.s.sec[1]), bytearray(self.s.sec[2])
        assert self.x.sec[0][:len(self.s.sec[0])] == self.s.sec[0] and len(self.s.sec[2]) == 4 * self.nt
        self.s.groups()
        assert self.s.sec1_tail < 4                             # the group packer walks from group to group: the new
        del sec1[len(sec1) - self.s.sec1_tail:]                 # ones start where the stock ones end, no padding between
        seen = {}
        for t in tiles:
            q = self.stream[t]
            if q not in seen:
                seen[q] = len(sec0)
                sec0 += q
            sec2 += struct.pack("<I", self.x.tiles[t].word & ~0x3FFFFF | seen[q])
        ids, renum = [], {}
        for f in frames:
            at = self.new_ids[f - self.old] & 0xFFFF
            g = self.groups[at]
            renum[f] = self.old + len(ids)
            ids.append(self.new_ids[f - self.old] & ~0xFFFF | len(sec1))
            sec1 += struct.pack("<H", len(g)) + self.hdr[at]
            p = at + 6
            for part in g:
                r = bytearray(self.x.sec[1][p:p + part.size])
                n = number.get(part.tile, part.tile)
                assert n < 4096
                r[1], r[2] = n & 255, r[2] & 0xF0 | n >> 8
                sec1 += r
                p += part.size
        sec0 += bytes(-len(sec0) % 4)
        sec1 += bytes(-len(sec1) % 4)
        assert len(sec1) < 65536
        o1 = 0x14 + len(sec0)
        o2 = o1 + len(sec1)
        raw = struct.pack("<5I", 6, 0x14, o1, o2, o2 + len(sec2)) + sec0 + sec1 + sec2 + self.s.sec[3]
        recs = sorted(a for u in units for a in u["records"])
        ap8 = struct.pack("<5I", 0x3138414D, self.blob, self.old, self.old + len(ids), len(recs)) + struct.pack("<%dI" % len(ids), *ids)
        ap8 += b"".join(struct.pack("<2I", a, renum.get(self.patch[a], self.patch[a])) for a in recs)
        self.check(raw, ap8, units)
        return raw, ap8

    def check(self, raw, ap8, units):
        """every restored record shows the picture of the full set, part by part"""
        y = dsp.DSP(raw)
        y.decode_all()
        old, count, n = struct.unpack_from("<3I", ap8, 8)
        ids = struct.unpack_from("<%dI" % (count - old), ap8, 20)
        walk = {o for o, _, _ in y.groups()}
        assert all(i & 0xFFFF in walk for i in ids), "a restored frame's group is outside the packed groups"
        g = groups_at(y, {i & 0xFFFF for i in ids})[0]
        got = dict(struct.iter_unpack("<2I", ap8[20 + 4 * (count - old):]))
        assert set(got) == {a for u in units for a in u["records"]}
        for a, f in got.items():
            w = self.patch[a]
            if f < old:
                assert f == w
                continue
            p, q = g[ids[f - old] & 0xFFFF], self.groups[self.new_ids[w - self.old] & 0xFFFF]
            assert len(p) == len(q)
            for i, j in zip(p, q):
                s, t = y.tiles[i.tile], self.x.tiles[j.tile]
                assert (i.flags, i.x, i.y, i.b3, s.wb, s.h, s.flag, s.raw) == (j.flags, j.x, j.y, j.b3, t.wb, t.h, t.flag, t.raw)


def load(c, folder):
    import mktag
    a0 = mktag.a0_file(c)[0]
    hot = GAME / "work/dsp/hot" / f"SP_PL{c:02X}.json"
    vol = {int(k): v for k, v in json.loads(hot.read_text()).items()} if hot.exists() else {}
    p = Path(folder)
    return Set(a0, mktag.stock_dsp(c), (p / f"SP_PL{c:02X}.DSP").read_bytes(), (p / f"PL{c:02X}.AP8").read_bytes(), vol)


def setup(stock11=False):
    global STOCK11
    STOCK11 = STOCK11 or stock11
    sys.argv = ["mktag.py", "x", "--dsm3", "--g4", "--l2g"] + ([] if STOCK11 else ["--norijp"])
    os.chdir(GAME / "tools/tagload")


def setup11(): setup(True)


def one(c, folder, out, budgets, stats, counts=None):
    """write the sets of character c -> (report line, row of afcounts.json); counts None: measure"""
    import mktag
    cache = GAME / "work/solo-dsm"
    s = load(c, folder)
    ranked = afcore.order(s.units, s.cost)
    if stats:
        return "%02X %s" % (c, afcore.coverage(ranked)), None
    base = None

    def ram(raw, ap8):
        nonlocal base
        import l2
        import sprite3
        if base is None:
            base = len(l2.pack_tier((Path(mktag.TIERDIRS[mktag.DSMT]) / f"SP_PL{c:02X}.DSP").read_bytes(), mktag.stock_dsp(c)))
        n = struct.unpack_from("<I", ap8, 12)[0]
        return len(l2.pack_tier(sprite3.solo(raw, cache), raw)) + 4 * n + (len(ap8) - 20 - 4 * (n - s.old)) + 12 - base
    sets = afcore.Counts(counts).sets(c, ranked, s.build, budgets) if counts else afcore.nested(ranked, s.build, ram, budgets)
    tot, log = sum(u["seen"] for u, _ in ranked), []
    for k, r in enumerate(sets):
        d = out / str(k + 1)
        d.mkdir(parents=True, exist_ok=True)
        for f in (d / f"SP_PL{c:02X}.DSP", d / f"PL{c:02X}.AP8"):
            f.unlink(missing_ok=True)
        if r and (not k or not sets[k - 1] or r[1] > sets[k - 1][1]):
            (d / f"SP_PL{c:02X}.DSP").write_bytes(r[0][0])
            (d / f"PL{c:02X}.AP8").write_bytes(r[0][1])
            log.append("%02X set %d: %d of %d animations, %.0f%% of the seen restored frames" % (
                c, k + 1, r[1], len(ranked), 100 * sum(u["seen"] for u, _ in ranked[:r[1]]) / max(tot, 1e-9)) + (", +%d B" % r[2] if r[2] is not None else ""))
    return "\n".join(log) or "%02X no restored animation" % c, (afcore.Counts.key(ranked), len(ranked), [r[1] if r else 0 for r in sets])


def show(results, jobs):
    rows = {}
    for (line, row), j in zip(results, jobs):
        print(line, flush=True)
        rows[j[0]] = row
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("set", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--budgets", default=",".join(map(str, BUDGETS)))
    ap.add_argument("--chars", default=",".join(map(str, range(23))))
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--stats", action="store_true", help="only print how much of the restored animation each size covers")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--stock11", action="store_true", help="the disc's own Norimaro (Japanese disc)")
    a = ap.parse_args()
    counts = str(HERE / "afcounts.json")
    a.set, a.out = a.set.resolve(), a.out.resolve()
    setup(a.stock11)
    budgets = [int(x) for x in a.budgets.split(",")]
    jobs = [(c, a.set, a.out, budgets, a.stats, None if a.measure or a.save else counts) for c in map(int, a.chars.split(","))]
    if a.jobs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(a.jobs, initializer=setup11 if a.stock11 else setup) as pool:
            rows = show(pool.map(one, *zip(*jobs)), jobs)
    else:
        rows = show((one(*j) for j in jobs), jobs)
    if a.save:
        afcore.Counts(counts).write(rows)


if __name__ == "__main__":
    main()
