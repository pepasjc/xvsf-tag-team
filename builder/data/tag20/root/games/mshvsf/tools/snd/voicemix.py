"""Per-sample playback rates for the MSHvSF sound ladder (mktag.py --voicemix), after games/mvc/tools/snd/voicemix.py.

The stock ladder (sndbank.LADDER) gives all effects of a level one rate and all voices another.  Here every sample gets
its own rate, encoded with the correction for the SPU's interpolation (games/mvc/tools/snd/sndhq.py resample_hq, same
loudness as the disc):

* loss(sample, cap) = how much the played sound differs from the disc's, in loudness (MvC voicemix.py);
* level i takes for every sample the encoding with the least loss + slope[i] * bytes;
* limit: no sample loses more than the stock ladder takes from it FLOOR levels further down.

The levels of the loader stay: same number, same entry order, sizes no larger than the stock ladder's for any bank set.
The hyper-finish calls (never loaded on 2 MB) keep the stock ladder.

    python voicemix.py [--workers N]      samples and loss table (work/snd/voicemix) and a summary
"""
import argparse
from copy import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
MVC = HERE.parents[2] / "mvc/tools/snd"
OUT = HERE.parents[1] / "work/snd/voicemix"
CAPS = range(14, 51)                         # semitones below 44.1 kHz; most of the disc's samples are at 36 (5.5 kHz)

for p in (str(HERE), str(HERE.parents[3])):
    if p not in sys.path:
        sys.path.insert(0, p)
import sndbank as s  # noqa: E402

assert Path(s.__file__).parent == HERE, "the MvC sndbank is loaded"


def mvc(name):
    """a module of the MvC sound tools (their folder has a sndbank.py of its own: not on sys.path)"""
    if "gauss" not in sys.modules:
        mvc_load("gauss")
    return mvc_load(name)


def mvc_load(name, _done={}):
    if name not in _done:
        spec = importlib.util.spec_from_file_location("gauss" if name == "gauss" else "mvc_" + name, MVC / f"{name}.py")
        m = importlib.util.module_from_spec(spec)
        if name == "gauss":
            sys.modules["gauss"] = m
        spec.loader.exec_module(m)
        _done[name] = m
    return _done[name]


def names():
    return list(range(s.NCHAR)) + [s.COMMON]


def label(c):
    return "COMMON" if c == s.COMMON else "%02X" % c


def users(c):
    """-> {sample offset: (class, entries)}, sample data; classes as in sndbank.Bank"""
    entries, data = s.parse(s.se_source(c))
    out = {}
    for e in entries:
        out.setdefault(e["off"], []).append(e)
    return {o: ("Q" if all(e["id"] >= s.FINISH for e in u) else "V" if s.is_voice(u) else "E", u) for o, u in out.items()}, data


def measure(c):
    """name, {offset: {"rows": [[cap, bytes, loss, volume factor]], "stock": [[level, bytes, loss]]}}; writes the samples"""
    hq, vm = mvc("sndhq"), mvc("voicemix")
    from tools.snd import adpcm
    samples, data = users(c)
    out, blob = {}, bytearray()
    for o, (cl, u) in samples.items():
        if cl == "Q":
            continue
        blk = s.sample_blocks(data, o * 8)
        r = min(e["snote"] - e["note"] for e in u)
        top = 127 - max(e["snote"] for e in u)
        fs = 44100 * 2 ** (-r / 12)

        def played(block, k):
            y = hq.play_pcm(adpcm.decode(block[16:]).astype(np.int64), fs * 2 ** (-k / 12)).astype(float)
            return y * 3000 / max(hq.rms(y), 1)
        base = played(blk, 0)
        ref = vm.loudness(base, len(base))

        def loss(block, k):
            return round(vm.loss(ref, vm.loudness(played(block, k), len(base))), 5)
        rows, stock = [[0, len(blk), 0.0, 1.0, len(blob)]], []
        blob += blk
        if not s.is_loop(blk):
            for cap in CAPS:
                k = min(cap - r, top)
                if k <= 0 or k == rows[-1][0]:
                    continue
                new, vol = hq.resample_hq(blk, k, fs)
                rows.append([k, len(new), loss(new, k), round(vol, 5), len(blob)])
                blob += new
        seen = {0: (len(blk), 0.0)}
        for level, caps in enumerate(s.LADDER):
            cap = caps[0 if cl == "V" else 1]
            k = 0 if cap == 0 or s.is_loop(blk) else min(max(0, cap - r), top)
            if k not in seen:
                old = s.resample_sample(blk, k)
                seen[k] = len(old), loss(old, k)
            stock.append([level, *seen[k]])
        out["%x" % o] = dict(rows=rows, stock=stock)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{label(c)}.bin").write_bytes(blob)
    s.levels(c)                              # the stock ladder of the same samples, kept in build/snd for levels() below
    return label(c), out, hashlib.sha256(blob).hexdigest()


def limit(stock, level, floor):
    """largest loss allowed at a (fractional) level of the stock ladder"""
    last = len(stock) - 1
    level = min(level + floor, last)
    k = int(level)
    a, b = stock[k][2], stock[min(k + 1, last)][2]
    return a + (b - a) * (level - k) + 1e-6


def pick(rows, slope, cap):
    good = [r for r in rows if r[2] <= cap]
    return min(good, key=lambda r: (r[2] + slope * r[1], r[1]))


class Rows:
    """pick() for every sample of every bank at once; {bank: [(rows, cap)]}"""

    def __init__(self, banks):
        rows = [r for samples in banks.values() for r, _ in samples]
        self.names, count = list(banks), [len(samples) for samples in banks.values()]
        self.bank = np.cumsum([0, *count[:-1]])
        self.at = np.cumsum([0, *[len(r) for r in rows[:-1]]])
        self.n = [len(r) for r in rows]
        self.size = np.array([q[1] for r in rows for q in r])
        self.loss = np.array([q[2] for r in rows for q in r], float)
        self.open = np.where(self.loss <= np.repeat([c for samples in banks.values() for _, c in samples], self.n), self.loss, np.inf)

    def chosen(self, slope):
        """rows with the least loss + slope * bytes, the smaller of two equal ones"""
        value = self.open + slope * self.size
        least = np.minimum.reduceat(value, self.at)
        if np.isinf(least).any():
            raise ValueError("a sample without a rate under its limit")
        return np.where(value == np.repeat(least, self.n), self.size, 1 << 40)

    def sizes(self, slope):
        """-> {bank: bytes}"""
        return dict(zip(self.names, np.add.reduceat(np.minimum.reduceat(self.chosen(slope), self.at), self.bank).tolist()))

    def mean(self, slope):
        """-> the mean loss"""
        size = self.chosen(slope)
        first = np.flatnonzero(size == np.repeat(np.minimum.reduceat(size, self.at), self.n))
        return float(np.mean(self.loss[first[np.searchsorted(first, self.at)]]))


def grades(tables, floor=1.5):
    """-> [(stock level of the limit, slope)] per level: COMMON + four mean characters shrink by one factor per level, and
    no bank set is larger at the last level than with the stock ladder"""
    count = s.NL
    last = count - 1
    chars = [n for n in tables if n != "COMMON"]
    stock = {n: [sum(t["stock"][k][1] for t in tables[n].values()) for k in range(count)] for n in tables}
    team = lambda z: z["COMMON"] + 4 * float(np.mean([z[n] for n in chars]))
    grid = np.linspace(0, last, 8 * last + 1)
    sizes = np.array([team({n: np.interp(x, range(count), stock[n]) for n in tables}) for x in grid])

    def best(x, target, final):
        """-> mean loss and the smallest slope that reaches the target with the limit of stock level x"""
        lo, hi = 0.0, 1.0
        rows = Rows({n: [(t["rows"], limit(t["stock"], x, floor)) for t in q.values()] for n, q in tables.items()})
        good = lambda z: team(z) <= target and (not final or all(z[n] <= stock[n][last] for n in tables))
        if not good(rows.sizes(hi)):
            return float("inf"), hi
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if good(rows.sizes(mid)) else (mid, hi)
        return rows.mean(hi), hi
    out, x0 = [], 0.0
    for i, target in enumerate(np.geomspace(sizes[0], sizes[-1], count)):
        x0 = max(x0, float(np.interp(-target, -sizes, grid)))
        # a tight limit can leave all the cut to a few samples: a looser one that loses clearly less in the mean wins
        tried = [(*best(x, target, i == last), x) for x in np.arange(x0, last + 1e-9, 1.0)] if 0 < i < last else [(*best(x0, target, i == last), x0)]
        least = min(tried)[0]
        _, slope, x0 = next(t for t in tried if t[0] <= least * 1.02 + 1e-6)
        out.append((x0, slope))
    return out


def stamp():
    h = hashlib.sha256()
    for p in (HERE / "sndbank.py", Path(__file__), MVC / "sndhq.py", MVC / "gauss.py"):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    for c in names():
        h.update(s.se_source(c))
    return h.hexdigest()


def load_tables():
    d = json.loads((OUT / "loss.json").read_text())
    if d["stamp"] != stamp():
        raise ValueError("stale voicemix table: run games/mshvsf/tools/snd/voicemix.py")
    return d


_cache = {}


def levels(c):
    """[Bank] per level: sndbank.levels() with the samples of --voicemix"""
    if c in _cache:
        return _cache[c]
    if "d" not in _cache:
        _cache["d"] = load_tables()
        _cache["g"] = grades(_cache["d"]["loss"])
    d, stock = _cache["d"], s.levels(c)
    table = d["loss"][label(c)]
    blob = (OUT / f"{label(c)}.bin").read_bytes()
    if hashlib.sha256(blob).hexdigest() != d["data"][label(c)]:
        raise ValueError("the voicemix samples do not belong to the table")
    samples, _ = users(c)
    entries, _ = s.parse(s.se_source(c))
    order = [e for e in entries if e["id"] < s.FINISH] + [e for e in entries if e["id"] >= s.FINISH]
    out = []
    for level, (x, slope) in enumerate(_cache["g"]):
        old = stock[level]
        _, stock_data = s.parse(old.data)
        body, place, rate, vol = bytearray(), {}, {}, {}
        dpart = None
        for o in sorted(samples, key=lambda o: samples[o][0] == "Q"):
            if samples[o][0] == "Q":                                    # as the stock ladder has it
                if dpart is None:
                    dpart = len(body)
                k, factor = old.k[o], 1.0
                block = s.sample_blocks(stock_data, next(b["off"] for a, b in zip(order, old.ents) if a["off"] == o) * 8)
            else:
                t = table["%x" % o]
                k, n, _, factor, at = t["rows"][0] if level == 0 else pick(t["rows"], slope, limit(t["stock"], x, 1.5))
                block = blob[at:at + n]
            place[o], rate[o], vol[o] = len(body) // 8, k, factor
            body += block
        dpart = len(body) if dpart is None else dpart
        new = [dict(e, off=place[e["off"]], snote=e["snote"] + rate[e["off"]],
                    vol=e["vol"] if vol[e["off"]] == 1 else min(127, round(e["vol"] * vol[e["off"]]))) for e in order]
        b = copy(old)
        b.ents, b.k = new, rate
        b.dpart, b.dall = dpart, len(body)
        b.data = struct.pack("<H", len(new)) + bytes(18) + s.pack(new) + bytes(body)
        if level == 0 and b.data != old.data:
            raise ValueError("level 0 is not the disc's bank")
        out.append(out[-1] if out and out[-1].data == b.data else b)
    _cache[c] = out
    return out


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        got = list(pool.map(measure, names()))
    tables = {n: t for n, t, _ in got}
    (OUT / "loss.json").write_text(json.dumps(dict(stamp=stamp(), loss=tables, data={n: h for n, _, h in got})))
    print("level  limit  mean bank bytes (stock ladder)  mean loss (stock ladder)")
    for i, (x, slope) in enumerate(grades(tables)):
        rows = [(pick(t["rows"], slope, limit(t["stock"], x, 1.5)), t["stock"][i]) for q in tables.values() for t in q.values()]
        n = len(tables)
        print("%5d %5.1f  %7d (%7d)  %.4f (%.4f)" % (i, x, sum(a[1] for a, _ in rows) / n, sum(b[1] for _, b in rows) / n,
                                                    np.mean([a[2] for a, _ in rows]), np.mean([b[2] for _, b in rows])))
