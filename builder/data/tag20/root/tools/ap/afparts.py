"""Arcade frame sets for XvSF tag battles: part of the restored animations, inside a RAM budget.

    python afparts.py SET OUT [--budgets 12,24,48] [--chars 1,2] [--stats] [--jobs N] [--save]

SET is a build8.py output folder (SP_PLxx.NSP + PLxx.AP8).  Writes OUT/1, OUT/2 ... with smaller sets in the same
format, one per budget (KB of RAM on top of the plain DSM3 file).  common/dsp/afcore.py picks the animations; the play
volume of the stock tiles (builder/data/hot_tiles.json) says how often fights show them.  How many fit a budget is in
afcounts.json; --save measures it again (slow) and writes the table, --measure measures without writing."""
import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "common/dsp"), str(ROOT / "tools"), str(ROOT / "tools/ap")]
import afcore  # noqa: E402
import xvtiers  # noqa: E402
from pepa.engines.capcom_dsp.nsp import NSP, parse_part  # noqa: E402

BUDGETS = (12, 24, 48)
DSM_RATIO = 0.72                    # DSM3 bytes per stock RLE byte, for the estimate only
HEAD = 40                           # AP8 1: header, 16 bytes of the animation header, frame table, (record, frame) pairs


class Data(NSP):
    """an NSP from bytes"""
    def __init__(self, data, name=""):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.NSP"
            p.write_bytes(data)
            super().__init__(str(p))
        self.path = name


def group(sec0, at):
    """parts of the frame at sec0 offset `at`, and the end of its bytes"""
    out = []
    while True:
        out.append(parse_part(sec0, at))
        at += out[-1].size
        if out[-1].flags & 0x80:
            return out, at


class Set:
    def __init__(self, overlay, stock, raw, ap8, volume):
        magic, self.char, self.blob, self.old, self.count, n = struct.unpack_from("<6I", ap8)
        assert magic == 0x01385041 and overlay[self.blob:self.blob + 16] == ap8[24:40]
        self.head = ap8[:HEAD]
        self.table = struct.unpack_from("<%dI" % self.count, ap8, HEAD)
        self.patch = dict(struct.iter_unpack("<HH", ap8[HEAD + 4 * self.count:]))
        assert len(self.patch) == n
        self.p, self.x, self.s = overlay, Data(raw), Data(stock)
        self.x.decode_all()
        for i in (0, 2, 3):
            m = len(self.s.sec[i])
            if i != 3:
                assert self.x.sec[i][:m] == self.s.sec[i], "the stock part of section %d changed" % i
        self.nt = len(self.s.tiles)
        self.n0, self.n3 = len(self.s.sec[0]), len(self.s.sec[3])
        self.stream = [self.x.sec[2][t.off:t.off + t.clen] for t in self.x.tiles]
        self.vol = volume
        units, names = afcore.join(self.walks(), self.patch)
        self.stockframe = {r: struct.unpack_from("<H", overlay, self.blob + r + 2)[0] & 0xFFF for r in self.patch}
        self.units = []
        for recs in units.values():
            frames = {self.patch[r] for r in recs if self.patch[r] >= self.old}
            tiles = {q.tile for f in frames for q in group(self.x.sec[0], self.table[f] & 0xFFFF)[0] if q.tile >= self.nt}
            self.units.append(dict(records=recs, frames=frames, tiles=tiles, names=[n for r in recs for n in names.get(r, [])],
                                   seen=sum(self.seen(self.stockframe[r]) for r in recs)))

    def u16(self, a):
        return struct.unpack_from("<H", self.p, a)[0]

    def walks(self):
        """((group, index), [record offsets from the animation header]) of every animation"""
        h = struct.unpack_from("<4I", self.p, self.blob)
        t = self.blob + h[0]
        g = [self.u16(t + 2 * i) for i in range(self.u16(t) // 2)]
        for k, base in enumerate(g):
            if not base:
                continue
            end = min([x for x in g if x > base] + [h[1] - h[0]])
            for j in range((end - base) // 2):
                a, out = h[1] + self.u16(t + base + 2 * j), []
                while len(out) < 400:
                    out.append(a)
                    if self.u16(self.blob + a + 2) >> 15:
                        break
                    a += 4
                yield (k, j), out
        # records no animation table entry starts (reached from code or behind an end mark): each run up to its end mark
        a, run = h[1], []
        while a + 4 <= h[2]:
            run.append(a)
            end = self.u16(self.blob + a + 2) >> 15
            a += 4 + 4 * end
            if end:
                yield ("run", run[0]), run
                run = []
        if run:
            yield ("run", run[0]), run

    def seen(self, frame):
        lo = self.table[frame] & 0xFFFF
        return afcore.seen(group(self.x.sec[0], lo)[0], self.x.tiles, self.vol, self.nt) if lo < self.n0 else 0.0

    def cost(self, u, tiles, frames):
        new = u["tiles"] - tiles
        n = sum(6 + 10 + 5.5 * len(group(self.x.sec[0], self.table[f] & 0xFFFF)[0]) for f in u["frames"] - frames)
        return sum(len(self.stream[t]) for t in new) * DSM_RATIO + 4 * len(new) + n + 1

    def build(self, units):
        """-> (NSP, AP8) with these units only"""
        frames = sorted(set().union(*(u["frames"] for u in units), set()))
        tiles = sorted(set().union(*(u["tiles"] for u in units), set()))
        number = {t: self.nt + i for i, t in enumerate(tiles)}
        s0, s1, s2, s3 = (bytearray(self.s.sec[i]) for i in range(4))
        at = {}
        for t in tiles:
            q = self.stream[t]
            if q not in at:
                at[q] = len(s2)
                s2 += q
            s1 += struct.pack("<I", self.x.tiles[t].word & ~0x3FFFFF | at[q])
        lows, table, renum, hints = {}, list(self.table[:self.old]), {}, []
        for f in frames:
            hi, lo = self.table[f] >> 16, self.table[f] & 0xFFFF
            assert hi >= self.n3
            if lo >= self.n0 and lo not in lows:
                parts, end = group(self.x.sec[0], lo)
                lows[lo] = len(s0)
                b = bytearray(self.x.sec[0][lo:end])
                p = 0
                for q in parts:
                    n = number.get(q.tile, q.tile)
                    b[p + 1], b[p + 2] = n & 255, b[p + 2] & 0xF0 | n >> 8
                    p += q.size
                s0 += b
            layout, zero, hint = struct.unpack_from("<3H", self.x.sec[3], hi)
            assert zero == 0
            pos = len(s3)
            if layout >= self.n3:                           # its own VRAM layout, behind the record
                n = len(group(self.x.sec[0], lo)[0])
                own = self.x.sec[3][layout:layout + 4 + n]
                assert layout == hi + 6 and struct.unpack_from("<H", own)[0] == layout - 8
                s3 += struct.pack("<3HH", pos + 6, 0, 0xFFFF, pos - 2) + own[2:]
            else:
                s3 += struct.pack("<3H", layout, 0, 0xFFFF)
            hints.append((pos, hint))
            renum[f] = len(table)
            table.append(pos << 16 | lows.get(lo, lo))
        for pos, hint in hints:                             # the frame that follows (prefetch): only when it is there
            if hint < self.n0 or hint in lows:
                struct.pack_into("<H", s3, pos + 4, lows.get(hint, hint))
        for s in (s0, s2, s3):
            s += bytes(-len(s) % 4)
        assert max(len(s0), len(s3)) < 0x10000 and len(s1) // 4 <= 4096 and len(table) <= 4096
        off = [16, 16 + len(s0), 16 + len(s0) + len(s1), 16 + len(s0) + len(s1) + len(s2)]
        raw = struct.pack("<4I", *off) + s0 + s1 + s2 + s3
        recs = sorted(r for u in units for r in u["records"])
        ap8 = bytearray(self.head)
        struct.pack_into("<2I", ap8, 16, len(table), len(recs))
        ap8 += struct.pack("<%dI" % len(table), *table)
        ap8 += b"".join(struct.pack("<HH", r, renum.get(self.patch[r], self.patch[r])) for r in recs)
        self.check(raw, bytes(ap8), units)
        return raw, bytes(ap8)

    def check(self, raw, ap8, units):
        """every restored record shows the full set's picture: parts, pixels, VRAM layout"""
        y = Data(raw)
        y.decode_all()
        count, = struct.unpack_from("<I", ap8, 16)
        table = struct.unpack_from("<%dI" % count, ap8, HEAD)
        got = dict(struct.iter_unpack("<HH", ap8[HEAD + 4 * count:]))
        assert set(got) == {r for u in units for r in u["records"]} and table[:self.old] == self.table[:self.old]
        assert [v & ~0x3FFFFF for v in (t.word for t in y.tiles[:self.nt])] == [t.word & ~0x3FFFFF for t in self.s.tiles]
        for r, f in got.items():
            a, b = table[f], self.table[self.patch[r]]
            p, _ = group(y.sec[0], a & 0xFFFF)
            q, _ = group(self.x.sec[0], b & 0xFFFF)
            assert len(p) == len(q)
            for i, j in zip(p, q):
                s, t = y.tiles[i.tile], self.x.tiles[j.tile]
                assert (i.flags, i.x, i.y, s.wb, s.h, s.raw) == (j.flags, j.x, j.y, t.wb, t.h, t.raw)
            la, lb = (struct.unpack_from("<H", v.sec[3], w >> 16)[0] for v, w in ((y, a), (self.x, b)))
            assert y.sec[3][la + 2:la + 4 + len(p)] == self.x.sec[3][lb + 2:lb + 4 + len(q)]


def load(c, folder):
    import region
    files = Path(region.FILES)
    vol = {int(k): v for k, v in json.loads((ROOT / "builder/data/hot_tiles.json").read_text()).get("%02X" % c, {}).items()}
    return Set((files / "P/P0" / f"PL{c:02X}_10.BIN").read_bytes(), (files / "A/A0" / f"SP_PL{c:02X}.NSP").read_bytes(),
               (folder / f"SP_PL{c:02X}.NSP").read_bytes(), (folder / f"PL{c:02X}.AP8").read_bytes(), vol)


def hot(c, tier="nspm4"):
    """tiles the mid tier keeps RLE (tools/xvsprite3.py)"""
    return xvtiers.hot(tier, c)


def one(c, folder, out, budgets, stats, counts=None):
    """write the sets of character c -> (report, row of afcounts.json); counts None: measure"""
    s = load(c, folder)
    ranked = afcore.order(s.units, s.cost)
    if stats:
        return "%02X %s" % (c, afcore.coverage(ranked)), None
    base = xvtiers.size("sprite3/nspm4", c)
    tmp = out / f"_{c:02X}.NSP"
    out.mkdir(parents=True, exist_ok=True)

    def ram(raw, ap8):
        import xvsprite3
        tmp.write_bytes(raw)
        return len(xvsprite3.encode(tmp, hot(c))) + 4 * struct.unpack_from("<I", ap8, 16)[0] - base
    log, last, tot = [], 0, sum(u["seen"] for u, _ in ranked)
    sets = afcore.Counts(counts).sets(c, ranked, s.build, budgets) if counts else afcore.nested(ranked, s.build, ram, budgets)
    for k, r in enumerate(sets):
        d = out / str(k + 1)
        d.mkdir(exist_ok=True)
        files = d / f"SP_PL{c:02X}.NSP", d / f"PL{c:02X}.AP8"
        for f in files:
            f.unlink(missing_ok=True)
        if r and r[1] > last:
            last = r[1]
            for f, b in zip(files, r[0]):
                f.write_bytes(b)
            log.append("%02X set %d: %d of %d animations, %.0f%% of the seen restored frames" % (
                c, k + 1, r[1], len(ranked), 100 * sum(u["seen"] for u, _ in ranked[:r[1]]) / max(tot, 1e-9)) + (", +%d B" % r[2] if r[2] is not None else ""))
    tmp.unlink(missing_ok=True)
    return "\n".join(log), (afcore.Counts.key(ranked), len(ranked), [r[1] if r else 0 for r in sets])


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
    ap.add_argument("--chars", default="0,1,2,3,4,5,6,7,12,13,17")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--stats", action="store_true", help="only print how much of the restored animation each size covers")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    counts = str(HERE / "afcounts.json")
    budgets = [int(x) for x in a.budgets.split(",")]
    jobs = [(int(c), a.set.resolve(), a.out.resolve(), budgets, a.stats, None if a.measure or a.save else counts) for c in a.chars.split(",")]
    if a.jobs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(a.jobs) as pool:
            rows = show(pool.map(one, *zip(*jobs)), jobs)
    else:
        rows = show((one(*j) for j in jobs), jobs)
    if a.save:
        afcore.Counts(counts).write(rows)


if __name__ == "__main__":
    main()
