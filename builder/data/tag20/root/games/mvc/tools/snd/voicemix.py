"""Per-sample playback rates for the MvC sound ladder (--voicemix).

The stock ladder gives every voice of a level one rate cap and every effect another (3.7 kHz from level 14 on).  Some
samples lose nothing at a low rate and others lose most of their sound, so the same bytes go further when each sample
gets its own rate.  All encoded samples come from the --voicehq / --voicefit ladder; only the choice per level changes:

* loss(sample, rate) = difference of the played sound (SPU gaussian model) from the sample at its disc rate, as
  loudness in 37 ERB bands over 23 ms frames, relative to the sample's own loudness;
* level i takes, for every sample, the encoding with the least loss + slope[i] * bytes;
* limit: no sample gets a rate below the one the stock ladder gives it FLOOR levels further down.

The slope is one number per level for all banks, set so that the mean size of four banks and COMMON falls by the same
factor from level to level.

    python voicemix.py [--workers N]      loss table (work/snd/voicemix/loss.json) and a summary
"""
import argparse
from collections import namedtuple
import hashlib
import json
import os
from pathlib import Path
import struct

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "work/snd/voicemix"
FLOOR = 1.5
FS, WIN, HOP = 44100, 1024, 256
Choice = namedtuple("Choice", "level size loss")


def bands():
    f = np.fft.rfftfreq(WIN, 1 / FS)
    erb = 21.4 * np.log10(1 + 0.00437 * f)
    return np.maximum(0, 1 - np.abs(erb[None] - np.arange(3, 40, 1.0)[:, None]))


def loudness(x, n, weight=bands()):
    x = np.asarray(x, float)[:n]
    x = np.pad(x, (WIN // 2, n - len(x) + WIN))
    frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP]
    power = np.abs(np.fft.rfft(frames * np.hanning(WIN))) ** 2 @ weight.T
    return (power + 1e7) ** 0.25 - 1e7 ** 0.25


def loss(ref, x):
    return float(np.abs(ref - x).sum() / max(ref.sum(), 1e-9))


def measure(name):
    """{sample offset: [[level, bytes, loss], ...]}, one row per distinct encoding, from the best level down"""
    import sndbank as s
    import sndhq as hq
    from tools.snd import adpcm
    ladder = s.levels(name)
    entries, data = s.parse(s.se_source(name))
    first, out = {}, {}
    for i, e in enumerate(entries):
        first.setdefault(e["off"], i)
    for o, i in first.items():
        rows, seen, ref = [], set(), None
        for level, bank in enumerate(ladder):
            e, size = bank.ents[i], bank.cls[o][1]
            if (e["snote"], size) in seen:
                continue
            seen.add((e["snote"], size))
            if s.is_loop(s.sample_blocks(data, o * 8)):
                rows.append([level, size, 0.0])
                break
            pos = 20 * (bank.n + 1) + e["off"] * 8
            pcm = adpcm.decode(bank.data[pos + 16:pos + size]).astype(np.int64)
            y = hq.play_pcm(pcm, FS * 2 ** ((e["note"] - e["snote"]) / 12)).astype(float)
            y *= 3000 / max(hq.rms(y), 1)              # the ladder keeps the loudness: compare the sound only
            if ref is None:
                n = len(y)
                ref = loudness(y, n)
            rows.append([level, size, round(loss(ref, loudness(y, n)), 5)])
        out["%x" % o] = rows
    return name, out


def at(rows, level):
    """the stock ladder's encoding of a sample at a level"""
    return [r for r in rows if r[0] <= level][-1]


def limit(rows, level, last):
    """largest loss allowed at a (fractional) level"""
    level = min(level + FLOOR, last)
    k = int(level)
    a, b = at(rows, k)[2], at(rows, min(k + 1, last))[2]
    return a + (b - a) * (level - k) + 1e-6


def pick(rows, slope, cap):
    return Choice(*min((r for r in rows if r[2] <= cap), key=lambda r: (r[2] + slope * r[1], r[1])))


def stock_size(table, level):
    """bytes at a fractional level of the stock ladder"""
    k = int(level)
    f = level - k
    size = lambda l: sum(at(r, l)[1] for r in table.values())
    return size(k) if not f else size(k) * (1 - f) + size(k + 1) * f


def team(size):
    """mean bytes of COMMON and four characters (Mega Man: the mean of his six variants)"""
    chars = [v for k, v in size.items() if len(k) == 2]
    chars.append(np.mean([v for k, v in size.items() if len(k) == 3]))
    return size["COMMON"] + 4 * float(np.mean(chars))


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


def grades(tables, count):
    """-> [(stock level the limit is taken from, slope)] per level"""
    last = count - 1
    grid = np.linspace(0, last, 8 * last + 1)
    sizes = np.array([team({n: stock_size(t, x) for n, t in tables.items()}) for x in grid])
    want = np.geomspace(sizes[0], sizes[-1], count)
    out = []
    for target in want:
        x = float(np.interp(-target, -sizes, grid))
        lo, hi = 0.0, 1.0                                # slope bisection (loss per byte)
        rows = Rows({n: [(r, limit(r, x, last)) for r in t.values()] for n, t in tables.items()})
        for _ in range(50):
            mid = (lo + hi) / 2
            total = team(rows.sizes(mid))
            lo, hi = (mid, hi) if total > target else (lo, mid)
        out.append((x, hi))
    return out


def stamp():
    import sndbank as s
    h = hashlib.sha256()
    for p in (HERE / "sndbank.py", HERE / "sndhq.py", Path(__file__)):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    for n in s.bank_names():
        h.update(s.se_source(n))
    return h.hexdigest()


def load_tables():
    d = json.loads((OUT / "loss.json").read_text())
    if d["stamp"] != stamp():
        raise ValueError("stale voicemix table: run games/mvc/tools/snd/voicemix.py")
    return d["loss"]


_cache = {}


def levels(name, ladder):
    """the bank's levels: samples of `ladder` (stock layout, --voicefit data included), entry order as the disc"""
    import sndbank as s
    from copy import copy
    if not _cache:
        _cache["t"] = load_tables()
        _cache["g"] = grades(_cache["t"], len(ladder))
    table, last = _cache["t"][name], len(ladder) - 1
    entries, _ = s.parse(s.se_source(name))
    result = []
    for x, slope in _cache["g"]:
        choice = {int(o, 16): pick(r, slope, limit(r, x, last)) for o, r in table.items()}
        body, offset, new = bytearray(), {}, []
        for i, e in enumerate(entries):
            o = e["off"]
            bank = ladder[choice[o].level]
            src = bank.ents[i]
            if o not in offset:
                pos = 20 * (bank.n + 1) + src["off"] * 8
                offset[o] = len(body) // 8
                body += bank.data[pos:pos + bank.cls[o][1]]
            new.append(dict(src, off=offset[o]))
        b = copy(ladder[0])
        b.n, b.dsize, b.ents = len(new), len(body), new
        b.cls = {o: (ladder[0].cls[o][0], c.size) for o, c in choice.items()}
        b.data = struct.pack("<H", len(new)) + bytes(18) + s.pack(new) + bytes(body)
        if result and b.data == result[-1].data:
            b = result[-1]
        result.append(b)
    return result


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    import sys
    os.environ["VOICEHQ"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    sys.path.insert(0, str(HERE))
    import sndbank
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        tables = dict(pool.map(measure, sndbank.bank_names()))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "loss.json").write_text(json.dumps(dict(stamp=stamp(), loss=tables)))
    last = sndbank.NL - 1
    print("level  stock level of the limit  team bytes  mean loss (stock ladder at the same size)")
    for i, (x, slope) in enumerate(grades(tables, sndbank.NL)):
        rows = [(pick(r, slope, limit(r, x, last)), at(r, int(x))[2]) for t in tables.values() for r in t.values()]
        size = team({n: sum(pick(r, slope, limit(r, x, last)).size for r in t.values()) for n, t in tables.items()})
        print("%5d  %5.1f  %7d  %.3f (%.3f)" % (i, x, size, np.mean([c.loss for c, _ in rows]), np.mean([u for _, u in rows])))
