"""XvSF tag battles with part of the restored arcade animations (mktagdisc.py --tag-frames=DIR; loader: tools/tagload/
tagload.c -DTAGFRAMES).

    python tagframes.py DIR              survey: every team, split and stage against release 1.5
    python tagframes.py DIR P1m,P1p,P2m,P2p@stage ...

DIR/1 and DIR/2 are sets of tools/ap/afparts.py.  A sprite file with frames has DSM3 pixels with the RLE tiles of the mid
or the fat tier, the frame table and the overlay halfwords that change (tfload() writes them after the load).

The loader goes through every combination of tiers that fits.  It finds the cheapest one to decode without frames (a main
counts three times), then the one with the most restored animation that costs at most FRCOST steps more.  The stock effects file
is used only with the tiers LOW or better, at a cost of at most EFFCOST.  survey() replays release 1.5's policy on its own files and compares."""
import hashlib
import itertools
import json
import os
import struct
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(HERE / "ap"), str(ROOT / "common/dsp")]
import region  # noqa: E402
import xvtiers  # noqa: E402

COMPACT, BASE, MID, FAT, F1, F2, F3 = range(7)
NTIER, NPLAIN, NSET = 7, 4, 3
MAGIC = 0x31465658
AFOPT = 0x80057fd6                                      # EX OPTIONS, ARCADE FRAMES (xvex.c ex_opt[2]): 0 = ON
CHARS = (0, 1, 2, 3, 4, 5, 6, 7, 12, 13, 17)            # the characters with cut animations
CYC = dict(xvh=100.0, xvm=30.0, dsm=28.0, g4=30.0, rle=9.0)     # cycles per decoded byte (docs/SPEED_ENGINE.md)
SETS = ((1, MID), (1, FAT), (2, FAT))                   # tiers 4..6: afparts set, RLE tiles of this tier
COST0, STEP, SHARES = 15.0, 1.35, 7                     # value byte: share in SHARES steps << 5 | cost steps over COST0
WEIGHT = (3, 1, 3, 1)                                   # P1 main, P1 partner, P2 main, P2 partner
LOW = (2, 1, 2, 1)                                      # lowest tiers next to the stock effects
FRCOST = 4
EFFCOST = 73                                            # highest cost of the plain plan next to the stock effects
MAXCOST = 1.02                                          # survey: weighted decode cost of the worst battle against 1.5
MAXDEAR = 0.5                                           # survey: per cent of battles whose mains together cost more than in 1.5


def code_size(c):
    return os.path.getsize(os.path.join(region.FILES, "P", "P0", "PL%02X_10.BIN" % (11 if c == 18 else c)))


@lru_cache(None)
def frame_file(folder, c, k):
    """sprite file of frame tier k (1..3), or None"""
    k, base = SETS[k - 1]
    src = Path(folder) / str(k)
    raw, ap8 = src / ("SP_PL%02X.NSP" % c), src / ("PL%02X.AP8" % c)
    if not raw.is_file():
        return None
    import afparts
    import xvsprite3
    a = ap8.read_bytes()
    hot = afparts.hot(c) if base == MID else _hot("nspfat2", c)
    cache = ROOT / "work/tagframes"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / hashlib.sha1((b"5" if xvsprite3.DSM5 else b"3") + raw.read_bytes() + a + repr(sorted(hot)).encode()).hexdigest()
    if not f.exists():
        packed = xvsprite3.encode(raw, hot)
        xvsprite3.verify(packed, raw, hot)
        overlay = Path(region.FILES, "P/P0", "PL%02X_10.BIN" % c).read_bytes()
        t = f.with_suffix(".%d" % os.getpid())
        t.write_bytes(packed + trailer(overlay, a, code_offset(c) + len(packed), len(packed)))
        t.replace(f)
    data = f.read_bytes()
    check(c, data, a)
    return data


def code_offset(c):
    return (code_size(c) // 8 + 1) * 8


def trailer(overlay, ap8, table_at, size):
    magic, _, blob, _, count, changes = struct.unpack_from("<6I", ap8)
    assert magic == 0x01385041 and overlay[blob:blob + 16] == ap8[24:40] and len(ap8) == 40 + 4 * (count + changes)
    half = {}
    for i, v in enumerate(struct.unpack("<2H", struct.pack("<I", table_at - blob))):
        half[blob + 8 + 2 * i] = v
    for rec, frame in struct.iter_unpack("<HH", ap8[40 + 4 * count:]):
        at = blob + rec + 2
        assert frame < count and at not in half
        half[at] = struct.unpack_from("<H", overlay, at)[0] & 0xF000 | frame
    assert all(a % 2 == 0 and a // 2 < 0xFFFF for a in half)
    b = ap8[40:40 + 4 * count]
    if (size + len(b) + 4 * len(half)) % 8:
        b += bytes(4)
    b += struct.pack("<2H", 0, 0xFFFF) + b"".join(struct.pack("<2H", v, a // 2) for a, v in sorted(half.items()))
    return b + struct.pack("<I", MAGIC)


def patched(overlay, data):
    """tfload(): the overlay after a sprite file is in RAM"""
    o = bytearray(overlay)
    if struct.unpack_from("<I", data, len(data) - 4)[0] != MAGIC:
        return bytes(o)
    p = len(data) - 4
    while True:
        p -= 4
        v, a = struct.unpack_from("<2H", data, p)
        if a == 0xFFFF:
            return bytes(o)
        struct.pack_into("<H", o, 2 * a, v)


def check(c, data, ap8):
    """the patched overlay reads the set's frame table and frames"""
    overlay = Path(region.FILES, "P/P0", "PL%02X_10.BIN" % c).read_bytes()
    assert len(data) % 8 == 0
    new = patched(overlay, data)
    blob, count = struct.unpack_from("<I", ap8, 8)[0], struct.unpack_from("<I", ap8, 16)[0]
    at = struct.unpack_from("<I", new, blob + 8)[0] + blob - code_offset(c)
    assert data[at:at + 4 * count] == ap8[40:40 + 4 * count]
    pairs = dict(struct.iter_unpack("<HH", ap8[40 + 4 * count:]))
    diff = {i for i in range(0, len(new) - 1, 2) if new[i:i + 2] != overlay[i:i + 2]}
    assert diff <= {blob + r + 2 for r in pairs} | {blob + 8, blob + 10}
    assert all(struct.unpack_from("<H", new, blob + r + 2)[0] & 0xFFF == f for r, f in pairs.items())


def files(folder, dirs):
    """{(c, tier): bytes or None}; dirs = build/ folders of the plain tiers (compact, base, mid, fat)"""
    out = {}
    for c in range(19):
        for t, d in enumerate(dirs):
            b = (ROOT / "build" / d / ("SP_PL%02X.NSP" % c)).read_bytes()
            assert struct.unpack_from("<I", b, len(b) - 4)[0] != MAGIC
            out[c, t] = b
        if out[c, BASE] == out[c, MID]:
            out[c, BASE] = None                                 # the base file is the mid file
        for k in range(1, NSET + 1):
            out[c, F1 + k - 1] = frame_file(str(folder), c, k) if c in CHARS else None
    return out


# ---- values ----
def _hot(d, c):
    return xvtiers.hot(d, c)


@lru_cache(None)
def costs(c):
    """decode cycles per byte in a fight: (release 1.5's compact, base, mid, fat), (this build's)"""
    vol = {int(k): v for k, v in json.loads((ROOT / "builder/data/hot_tiles.json").read_text()).get("%02X" % c, {}).items()}
    tot = sum(vol.values()) or 1

    def mean(cold, hot):
        return sum(v * (CYC["rle"] if t in hot else CYC[cold]) for t, v in vol.items()) / tot if vol else CYC[cold]
    mid, fat = _hot("nspm4", c), _hot("nspfat2", c)
    old = mean("xvh", _hot("nsph4", c)), mean("xvm", ()), mean("xvm", mid), mean("xvm", fat)
    return old, (mean("g4", ()), mean("dsm", ()), mean("dsm", mid), mean("dsm", fat))


@lru_cache(None)
def shares(folder, c, k):
    """(share of the seen restored frames in set k, decoded bytes it adds per byte decoded today)"""
    import afparts
    from pepa.engines.capcom_dsp.nsp import NSP  # noqa: F401
    f = Path(folder) / str(k) / ("PL%02X.AP8" % c)
    if not f.is_file():
        return None
    full = afparts.load(c, ROOT / "work/xaf")
    ap8 = f.read_bytes()
    count = struct.unpack_from("<I", ap8, 16)[0]
    recs = {r for r, _ in struct.iter_unpack("<HH", ap8[40 + 4 * count:])}

    def group(frame):
        return full.table[frame] & 0xFFFF
    # Set.seen() counts every fight's use of a stock frame group; an animation gets its part of it
    runs = Counter()
    for name, walk in full.walks():
        if name[0] != "run":
            shown = [full.u16(full.blob + r + 2) & 0xFFF for r in walk]
            runs.update(g for g, _ in itertools.groupby(group(v) for v in shown if v < full.old))
    seen = extra = tot = 0.0
    for u in full.units:
        n = {r: full.seen(full.stockframe[r]) / max(1, runs[group(full.stockframe[r])]) for r in u["records"]}
        tot += sum(n.values())
        if set(u["records"]) <= recs:
            seen += sum(n.values())
            for r in u["records"]:
                if full.patch[r] >= full.old:
                    parts = afparts.group(full.x.sec[0], group(full.patch[r]))[0]
                    extra += n[r] * sum(full.x.tiles[p.tile].wb * full.x.tiles[p.tile].h for p in parts)
    return seen / (tot or 1), extra / (sum(full.vol.values()) or 1)


def cost(folder, c, t):
    new = costs(c)[1]
    if t < F1:
        return new[t]
    k, base = SETS[t - F1]
    s = shares(str(folder), c, k)
    return new[base] + CYC["dsm"] * s[1] if s else None


def share(folder, c, t):
    return shares(str(folder), c, SETS[t - F1][0])[0] if t >= F1 and c in CHARS else 0.0


@lru_cache(None)
def values(folder):
    """{(c, tier): share << 5 | cost}"""
    out = {}
    for c in range(19):
        for t in range(NTIER):
            k = cost(folder, c, t) if t < F1 or c in CHARS else None
            if k is None:
                out[c, t] = 0
                continue
            h = round(share(folder, c, t) * SHARES)             # 0: hardly ever seen, never worth its decode cost
            out[c, t] = h << 5 | min(31, max(0, round((k - COST0) / STEP)))
    return out


# ---- the loader's policy ----
class Model:
    def __init__(self, folder, dirs, eff):
        import tagpolicy
        self.tp, self.folder = tagpolicy, str(folder)
        self.files = files(folder, dirs)
        self.size = {k: (len(b) + 7) // 8 if b else 0 for k, b in self.files.items()}
        self.code = [(code_size(c) >> 3) + 1 for c in range(19)]
        self.val = values(self.folder)
        self.eff = eff                                          # sizes: DSM3, stock

    def cap(self, stage, stock):
        tp = self.tp
        return tp.LIMIT - tp.POOL - (tp.HEAPBASE + ((((tp.S2PRE[stage] + ((self.eff[stock] + 3) & ~3)) >> 3) + 1) << 3))

    def search(self, lst, cap, low, nt=NTIER):
        """(score, tiers) of the loader's search(); score 0: nothing fits"""
        import numpy as np
        room = (cap >> 3) - sum(self.code[c] for c in lst if c >= 0)
        n, h, k = np.zeros((3,) + (nt,) * 4, int)
        for i, c in enumerate(lst):
            shape = [1] * 4
            shape[i] = nt if c >= 0 else 1
            v = np.array([self.val[c, t] for t in range(nt)] if c >= 0 else [0])
            n += np.array([self.size[c, t] if t >= low[i] and self.size[c, t] else 0x40000 for t in range(nt)] if c >= 0 else [0]).reshape(shape)
            h += (v >> 5).reshape(shape)
            k += WEIGHT[i] * (v & 31).reshape(shape)
        fit = n <= room
        plain = tuple(slice(0, NPLAIN) for _ in lst)
        if not fit[plain].any():
            return 0, (0,) * 4
        least = k[plain][fit[plain]].min()
        if any(low) and least > EFFCOST:
            return 0, (0,) * 4
        score = np.where(fit & (k <= least + FRCOST), 512 + 8 * h - k, 0)
        at = np.unravel_index(int(score.argmax()), score.shape)
        return int(score[at]), tuple(int(t) for t in at)

    def plan(self, team, stage, frames=True):
        lst = self.tp.dedupe(team)
        nt = NTIER if frames else NPLAIN
        for eff in (1, 0):
            v, tier = self.search(lst, self.cap(stage, eff), LOW if eff else (0,) * 4, nt)
            if v:
                return dict(list=lst, eff=eff, tier=tier, value=v)
        return dict(list=lst, eff=0, tier=None, value=0)


@lru_cache(None)
def release():
    """tools/tagpolicy.py on release 1.5's files"""
    import importlib.util
    argv, sys.argv = sys.argv, sys.argv[:1]
    try:
        spec = importlib.util.spec_from_file_location("tagpolicy15", HERE / "tagpolicy.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    finally:
        sys.argv = argv
    return m


def teams():
    chars = [c for c in range(18) if c != 8]
    for t in itertools.combinations(chars, 4):
        for a, b in itertools.combinations(range(4), 2):
            r = [x for x in range(4) if x not in (a, b)]
            yield t[a], t[r[0]], t[b], t[r[1]]


def survey(m, step=1, frames=True, log=print):
    old = release()
    back = {0: 1, 1: 0, 2: 3, 3: 2}                             # tagpolicy tier -> index of costs()[0]
    n = compact = oldcompact = dearer = worseeff = eff = oldeff = 0
    level = [0] * NTIER
    shown = main = 0.0
    nshare = nmain = 0
    ratio, bad, mains, both = [], [], [], []
    for team in itertools.islice(teams(), 0, None, step):
        for stage in range(11):
            p, q = m.plan(team, stage, frames), old.plan(list(team), stage)
            n += 1
            if p["tier"] is None:
                bad.append((team, stage))
                continue
            now = [cost(m.folder, c, t) if c >= 0 else 0 for c, t in zip(p["list"], p["tier"])]
            then = [costs(c)[0][back[t]] if c >= 0 else 0 for c, t in zip(q["list"], q["tier"])]
            new, was = (sum(w * x for w, x in zip(WEIGHT, v)) for v in (now, then))
            ratio.append(new / was)
            mains += [now[i] / then[i] for i in (0, 2)]
            both.append((now[0] + now[2]) / (then[0] + then[2]))
            dearer += new > was * 1.0001
            worseeff += p["eff"] < q["eff"]
            eff += p["eff"]
            oldeff += q["eff"]
            compact += COMPACT in p["tier"]
            oldcompact += q["strong"] != 0
            for i, (c, t) in enumerate(zip(p["list"], p["tier"])):
                level[t] += 1
                if c in CHARS:
                    s = share(m.folder, c, t)
                    shown += s
                    nshare += 1
                    if i in (0, 2):
                        main += s
                        nmain += 1
    ratio.sort()
    k = 100.0 / n
    log("%d battles: no fit %d, compact %.2f %% (release %.2f %%), stock effects %.1f %% (release %.1f %%, lost in %.2f %%)" % (
        n, len(bad), compact * k, oldcompact * k, eff * k, oldeff * k, worseeff * k))
    log("tiers compact/base/mid/fat/set 1/2/3: " + " ".join("%.1f" % (x * k / 4) for x in level))
    log("restored animation shown: %.1f %% of what was cut (mains %.1f %%)" % (100 * shown / nshare, 100 * main / nmain))
    log("decode cost against the release: median %.2f, p95 %.2f, max %.2f; dearer in %.2f %%" % (
        ratio[len(ratio) // 2], ratio[len(ratio) * 95 // 100], ratio[-1], dearer * k))
    mains.sort()
    log("a main's decode cost against the release: median %.2f, p95 %.2f, max %.2f; more than 2 %% dearer in %.2f %%" % (
        mains[len(mains) // 2], mains[len(mains) * 95 // 100], mains[-1], 100 * sum(x > 1.02 for x in mains) / len(mains)))
    slow = 100 * sum(x > 1.0001 for x in both) / len(both)
    log("both mains' decode cost against the release: max %.2f, dearer in %.2f %%" % (max(both), slow))
    return bad, ratio[-1] > MAXCOST or slow > MAXDEAR, worseeff


BANKS = "sprite5" if "--dsm5" in sys.argv else "sprite3"
SPRITE3 = tuple(f"{BANKS}/{d}" for d in ("g4", "nspm", "nspm4", "nspfat2"))


def model(folder):
    return Model(Path(folder).resolve(), SPRITE3, (os.path.getsize(ROOT / "build" / BANKS / "nspm_eff/SP_EFF1.NSP"),
                                                  os.path.getsize(os.path.join(region.FILES, "A/A2/SP_EFF1.NSP"))))


# ---- directory sector (tagload.c struct fdir, struct tfval) ----
def tables(m, code, lba, lba2, eff):
    """616 bytes of tables; code / eff: file entries, lba / lba2: first sector of mid.. / compact.. per character"""
    d = code + b"".join(struct.pack("<7H", *(m.size[c, t] for t in range(NTIER))) for c in range(19)) + bytes(38)
    assert len(d) == 456 and max(m.size.values()) < 0x10000
    d += b"".join(struct.pack("<2I", lba[c] + 150, lba2[c] + 150) for c in range(19)) + eff
    assert len(d) == 616
    return d


def value_bytes(m):
    return bytes(m.val[c, t] for c in range(19) for t in range(NTIER))


if __name__ == "__main__":
    mod = model(sys.argv[1])
    if len(sys.argv) > 2 and not sys.argv[2].startswith("--"):
        for a in sys.argv[2:]:
            ids, _, st = a.partition("@")
            print(a, mod.plan([int(x) for x in ids.split(",")], int(st)))
    else:
        survey(mod, int(sys.argv[2][7:]) if len(sys.argv) > 2 else 1)
