"""Per-sample playback rates for XvSF's 2 MB sound levels (mktagdisc.py --ratemix; tools/sndpatch.py LEVELS).

A level of the stock ladder brings every sample above its cap down to it.  Some samples lose nothing by that and others
lose much, so here every sample of a level gets its own rate: the least mean loss (games/mvc/tools/snd/voicemix.py:
loudness in 37 bands of the sound as the SPU plays it) with a bank no larger than the stock level's, and no sample worse
than the worst one of that stock level.  The encodings correct the SPU's interpolation (games/mvc/tools/snd/sndhq.py).

    python tools/snd/ratemix.py [--workers N]      banks to work/snd/ratemix and a summary
"""
import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MVC = ROOT / "games/mvc/tools/snd"
OUT = ROOT / "work/snd/ratemix"
CAPS = (26000, 24000, 22000, 20000, 18500, 17000, 15800, 14800, 13800, 12800, 11900, 11025, 10000, 9000, 8000)
MOST = {(0x0c, 3): 72144}       # (bank, level): bytes at most.  Without it one team (Gambit, Juggernaut, Magneto, Dhalsim) has
                               # 224 bytes more than the sound memory; Dhalsim loses the least by it
US_MAIN = 238768                # XS_MAIN.VB on the US disc.  The Japanese disc's is 80 bytes bigger, at every level: they go off Dhalsim's
FINE = tuple(round(40000 * 0.98 ** i) for i in range(80))       # the rates to choose from in such a bank
sys.path[:0] = [p for p in (str(HERE.parent), str(ROOT)) if p not in sys.path]


def most(b, level, room):
    """bytes a bank may have at a level that has `room` without a rate per sample"""
    if (b, level) not in MOST: return room
    return min(room, MOST[b, level] - max(0, (ROOT / "disc/files/SE/VB2/XS_MAIN.VB").stat().st_size - US_MAIN))


def tools():
    """sndhq, voicemix of MvC (its folder also has a sndbank.py: imported through a path that is taken away again)"""
    sys.path.insert(0, str(MVC))
    try:
        import sndhq
        import voicemix
    finally:
        sys.path.remove(str(MVC))
    return sndhq, voicemix


def raised(tones, cap):
    """pitch raise (1/128 semitone) that brings the highest of the tones to the cap, as sndpatch.cap_bank"""
    import sndpatch
    need = max(Decimal((t + 12) * 128 - x.pitch128()) + sndpatch._c128(cap) for _, t, x in tones)
    return max(0, int(need.to_integral_value(rounding="ROUND_CEILING")))


def encode(pcm, d, rate):
    """the sample d / 128 semitones lower, treble and loudness as the disc's when played"""
    import sndpatch
    from snd import resample
    hq, _ = tools()
    low = resample.resample(pcm, *resample.pow2_ratio(d)).astype(float)
    new = rate * 2 ** (-d / 1536)
    y = np.convolve(low, hq.design(rate, new))[hq.NT // 2:hq.NT // 2 + len(low)]
    peak = float(min(32000, max(int(np.abs(pcm).max()), 30000)))
    a, b = hq.rms(hq.play_pcm(pcm, rate)), hq.rms(hq.play_pcm(np.round(y), new))
    y *= min(a / b if b else 1.0, 10 ** (hq.MAKEUP_DB / 20), peak / max(1.0, np.abs(y).max()))
    return sndpatch._vag_new(np.round(y).astype(np.int64))


def bank(b):
    """-> (bank, bytes of the levels before and after, losses before and after); writes OUT/<bank>_<level>.vh / .vb"""
    import sndpatch as sp
    hq, vm = tools()
    make = sp.xs_bank if b == sp.XSB else lambda: sp.chr_bank(b)
    v = make()
    users = {}
    for p, t, x in v.slots():
        users.setdefault(x.vag, []).append((p, t, x))
    base, ref, rows = {}, {}, {}

    def loss(g, body, d):
        pcm = np.asarray(sp._vag_pcm(body)).astype(np.int64)
        y = hq.play_pcm(pcm, base[g] * 2 ** (-d / 1536)).astype(float)
        y *= 3000 / max(hq.rms(y), 1)
        if g not in ref:
            ref[g] = vm.loudness(y, len(y)), len(y)
        return vm.loss(ref[g][0], vm.loudness(y, ref[g][1]))
    for g, us in users.items():
        base[g] = max(x.rate(t) for _, t, x in us)
        rows[g] = [(0, len(v.vags[g]), loss(g, v.vags[g], 0), v.vags[g])]
        pcm = np.asarray(sp._vag_pcm(v.vags[g])).astype(np.int64)
        for cap in FINE if any(k == b for k, _ in MOST) else CAPS:
            d = raised(us, cap)
            if d > rows[g][-1][0]:
                body = encode(pcm, d, base[g])
                rows[g].append((d, len(body), loss(g, body, d), body))
    report = []
    for level, cap in enumerate(sp.LEVELS):
        old = sp.cap_bank(make(), cap)
        shift = {g: raised(us, cap) if cap else 0 for g, us in users.items()}
        was = {g: loss(g, old.vags[g], shift[g]) for g in users}
        room = sum(len(old.vags[g]) for g in users)
        room = most(b, level, room)
        worst = max(was.values())
        can = {g: [r[:3] + (i,) for i, r in enumerate(rows[g]) if r[2] <= max(worst, 1e-9)] + [(shift[g], len(old.vags[g]), was[g], -1)] for g in users}
        pick = lambda slope: {g: min(can[g], key=lambda r: (r[2] + slope * r[1], r[1])) for g in users}
        lo, hi = 0.0, 1.0
        if sum(r[1] for r in pick(0.0).values()) <= room:
            hi = 0.0
        for _ in range(50 if hi else 0):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if sum(r[1] for r in pick(mid).values()) <= room else (mid, hi)
        best = pick(hi)
        while (b, level) in MOST:                               # to the last byte: the biggest gain that still fits
            left = room - sum(r[1] for r in best.values())
            more = [(best[g][2] - r[2], g, r) for g in users for r in can[g] if r[1] - best[g][1] <= left and r[2] < best[g][2]]
            if not more: break
            _, g, r = max(more)
            best[g] = r
        now = {g: r[2] for g, r in best.items()}
        if sum(r[1] for r in best.values()) > room or sum(now.values()) >= sum(was.values()):
            assert (b, level) not in MOST
            best, now, new = None, was, old
        else:
            new = make()
            for g, (d, _, _, i) in best.items():
                new.vags[g] = old.vags[g] if i < 0 else rows[g][i][3]
                if d:
                    for p, t, x in new.users(g):
                        x.set_pitch128(x.pitch128() + d)
        vh, vb = new.build()
        assert len(vb) <= len(old.build()[1])
        (OUT / f"{b}_{level}.vh").write_bytes(vh)
        (OUT / f"{b}_{level}.vb").write_bytes(vb)
        report.append([room, len(vb), sum(was.values()) / len(was), sum(now.values()) / len(now), worst, max(now.values()), len(old.build()[1])])
    return b, report


def stamp():
    import sndpatch
    h = hashlib.sha256(sndpatch._src_key().encode())
    for p in (Path(__file__), MVC / "sndhq.py", MVC / "gauss.py", MVC / "voicemix.py"):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def banks():
    """{(level, bank): (vh, vb)}, as sndpatch.banks()"""
    d = json.loads((OUT / "index.json").read_text())
    if d["stamp"] != stamp():
        raise ValueError("stale banks: run tools/snd/ratemix.py")
    out = {}
    for name, digest in d["files"].items():
        b, level = map(int, name.split("_"))
        data = [(OUT / f"{name}.{e}").read_bytes() for e in ("vh", "vb")]
        if hashlib.sha256(b"".join(data)).hexdigest() != digest:
            raise ValueError(f"changed bank {name}")
        out[level, b] = tuple(data)
    return out


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--reuse", help="another source tree with current banks: taken over where its disc has the same sound files")
    args = parser.parse_args()
    os.environ["XV_PITCHFIX"] = "1"                      # as the release recipe (--pitchfix)
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    import sndpatch
    OUT.mkdir(parents=True, exist_ok=True)
    got, todo = {}, list(range(18)) + [sndpatch.XSB]
    if args.reuse:
        other = Path(args.reuse); report = json.loads((other / "work/snd/ratemix/index.json").read_text())["report"]
        names = lambda b: ["SE/%s2/XS_MAIN.%s" % (k, k) if b == sndpatch.XSB else "SE/%s0/CHR%02X.%s" % (k, b, k) for k in ("VH", "VB")] + \
            ["SE/VB2/XS_MAIN.VB"] * any(k == b for k, _ in MOST)            # (its size sets the limit)
        for b in todo[:]:
            if all((ROOT / "disc/files" / n).read_bytes() == (other / "disc/files" / n).read_bytes() for n in names(b)):
                for p in (other / "work/snd/ratemix").glob(f"{b}_*.v?"): (OUT / p.name).write_bytes(p.read_bytes())
                got[b] = report[str(b)]; todo.remove(b)
        print("taken over: %d banks, to encode: %s" % (len(got), todo))
    with ProcessPoolExecutor(args.workers) as pool:
        got.update(pool.map(bank, todo))
    files = {}
    for b, levels in got.items():
        for level, _ in enumerate(levels):
            data = b"".join((OUT / f"{b}_{level}.{e}").read_bytes() for e in ("vh", "vb"))
            files[f"{b}_{level}"] = hashlib.sha256(data).hexdigest()
    (OUT / "index.json").write_text(json.dumps(dict(stamp=stamp(), files=files, report=got)))
    for level in range(len(sndpatch.LEVELS)):
        q = np.array([r[level] for r in got.values()])
        print("level %d: bytes %d -> %d, mean loss %.4f -> %.4f, worst sample %.3f -> %.3f" % (level, *q[:, :2].sum(0), *q[:, 2:4].mean(0), *q[:, 4:6].max(0)))
