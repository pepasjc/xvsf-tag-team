"""The sprite sets and sounds the last step of a 2.0 recipe needs (tools/recipe20.py, step "sets"), encoded by several processes.

    python tools/sets20.py xvsf --dsm5 --tag DIR [--workers N]
    python tools/sets20.py mshvsf --solo DIR --tag DIR --arcade ZIP.. [--workers N]
    python tools/sets20.py mvc --solo DIR [--weights 0,1] [--sharex=10:08] [--workers N]
    python tools/sets20.py mvc8 --arcade ZIP.. [--workers N]
    python tools/sets20.py mvcrefs [--workers N]

--solo   the set with every restored animation, for TAG OFF (one fighter in memory)
--tag    the smaller sets for tag battles (afparts.py)
xvsf also has the helpers' sprites of TAG OFF (tools/tagoff.py) and mvc the files two characters share (tools/speed5/pairs.py);
mvc8: the music of the select screen and the voice banks of the 8 MB part (mshvsf --arcade: its voice banks too); mvcrefs: the
search for box data references in every character's code (tools/sec3/s3refs.py).
The encoders keep what they made under the hash of their input (work/tagframes, work/solo-dsm, work/pair-dsm, ..).  The build step
calls the same functions and finds it there; without this step it makes the same files, one after the other.
"""
import argparse
import functools
import os
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MSH, MVC = ROOT / "games/mshvsf", ROOT / "games/mvc"
sys.path[:0] = [str(ROOT / "common/dsp"), str(ROOT / "tools")]


def xvsf(a):
    import tagframes
    import tagoff
    return ([("xvsf_partner", c) for c in tagoff.FIGHTERS] +
            [("xvsf_tag", a.tag, c, k) for c in tagframes.CHARS for k in range(1, tagframes.NSET + 1)])


def xvsf_partner(c):
    import tagoff
    import xvsprite3
    assert xvsprite3.DSM5, "--dsm5 is missing"
    tagoff.partner_sprites(c)                        # TAG OFF: the helper's sprites, kept in build/sprite5/partner


def xvsf_tag(folder, c, k):
    import tagframes
    import xvsprite3
    assert xvsprite3.DSM5, "--dsm5 is missing"
    tagframes.frame_file(folder, c, k)


def mshvsf(a):
    return ([("msh_solo", a.solo, c) for c in range(23)] + [("msh_tag", a.tag, c, k) for c in range(23) for k in range(1, 4)] +
            [("msh_bank", c, tuple(a.arcade)) for c in [*range(23), msh_banks().S.COMMON]])


def msh():
    sys.path[:0] = [p for p in (str(MSH / "tools/tagload"), str(MSH / "tools/l2")) if p not in sys.path]
    import soloframes
    return soloframes, MSH / "work/solo-dsm"


def msh_solo(folder, c):
    solo, cache = msh()
    solo.tiers((Path(folder) / f"SP_PL{c:02X}.DSP").read_bytes(), cache)


def msh_tag(folder, c, k):
    solo, cache = msh()
    path = Path(folder) / str(k) / f"SP_PL{c:02X}.DSP"
    if path.exists():
        solo.tag_pixels(path.read_bytes(), solo.hot_file([MSH / "work/dsp/dsm5_hot16", MSH / "work/dsp/dsm5"], c), cache)


def msh_banks():
    sys.path[:0] = [p for p in (str(MSH / "tools/snd"),) if p not in sys.path]
    import sn8build
    sn8build.FULL = True                             # --sn8full
    return sn8build


@functools.lru_cache(1)
def msh_samples(arcade):
    return msh_banks().arcade_samples(arcade)


def msh_bank(c, arcade):
    msh_banks().build(c, msh_samples(arcade), "arc")


def mvc(a):
    sys.path.insert(0, str(MVC / "tools/speed5"))
    import pairs
    skip = {tuple(int(h, 16) for h in x.split(":")) for x in a.sharex.split(",") if x}
    return ([("mvc_solo", a.solo, c) for c in range(1, 23)] +
            [("mvc_pair", b, u, float(w)) for b, u in pairs.PAIRS for w in a.weights.split(",")
             if (b, u) not in skip and (MVC / "work/codec2/pairtree" / f"pair_{b:02X}_{u:02X}.json").exists()])


def mvc_solo(folder, c):
    sys.path[:0] = [p for p in (str(MVC / "tools/tagload"), str(MVC / "tools/l2")) if p not in sys.path]
    import soloarc
    raw = soloarc.r8(folder, c)
    size, start = struct.unpack_from("<2I", raw, 8)
    soloarc.solo_tiers(raw[start:start + size], raw, MVC / "work/solo-dsm")


def mvc_pair(b, u, weight):
    import sprite5
    a = (MVC / "work/codec2/pairtree/games/mvc/work/dsp/files" / f"PL{b:02X}_10.A0").read_bytes()
    at, size = struct.unpack_from("<2I", a, 12)
    sprite5.solo(a[at:at + size], MVC / "work/pair-dsm", weight)


def mvc8(a):
    return [("mvc_music", k) for k in (0, 1)] + [("mvc_bank", name, tuple(a.arcade)) for name in banks().S.bank_names()]


def mvc_music(k):
    sys.path[:0] = [p for p in (str(MVC / "tools/ap8"),) if p not in sys.path]
    import xamus
    xamus.channel(xamus.equalise(xamus.decode(str(MVC / "disc/mvc.bin"))[k]))


def refs():
    sys.path[:0] = [p for p in (str(MVC / "tools/sec3"),) if p not in sys.path]
    import s3refs
    return s3refs


def mvcrefs(a):
    return [("mvc_refs", c) for c in refs().D.char_ids("mvc")]


def mvc_refs(c):
    try: refs().scan(c)
    except ValueError: pass                          # a character without the standard animation data: l1b.py skips it too


def banks():
    sys.path[:0] = [p for p in (str(MVC / "tools/snd"),) if p not in sys.path]
    import sn8build
    return sn8build


@functools.lru_cache(1)
def samples(arcade):
    return banks().arcade_samples(arcade)


def mvc_bank(name, arcade):
    banks().build(name, samples(arcade), "arc")


def job(task):
    t = time.time()
    globals()[task[0]](*task[1:])
    return time.time() - t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game", choices=["xvsf", "mshvsf", "mvc", "mvc8", "mvcrefs"])
    ap.add_argument("--dsm5", action="store_true", help="read by tools/xvsprite3.py")
    ap.add_argument("--solo")
    ap.add_argument("--tag")
    ap.add_argument("--arcade", nargs="+")
    ap.add_argument("--weights", default="0,1")
    ap.add_argument("--sharex", default="")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    a.solo, a.tag = (p and os.path.abspath(p) for p in (a.solo, a.tag))
    tasks = globals()[a.game](a)
    with ProcessPoolExecutor(a.workers) as pool:
        times = list(pool.map(job, tasks))
    print("%d sets, %.0f s of work, longest %.1f s" % (len(times), sum(times), max(times)))


if __name__ == "__main__":
    main()
